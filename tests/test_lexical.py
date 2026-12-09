"""Token preservation and real Qdrant migration/retrieval checks."""
import json
import logging
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

from agent_with_tools.harness.config import Settings
from agent_with_tools.plugins.articles.lexical import BilingualBM25, lexical_identity
from agent_with_tools.plugins.articles.store import KnowledgeStore

CACHE = Path(tempfile.gettempdir()) / 'agentic-rag-bm25-test-cache'


class LexicalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.encoder = BilingualBM25(CACHE)

    def test_marks_identifiers_negation_and_english_morphology(self):
        tokens=self.encoder.tokens('ไม่ ห้าม ซื้อ ERR-401 API_KEY Project-A bge-m3 not monitoring')
        for term in ['ไม่','ห้าม','ซื้อ','err-401','api_key','project-a','bge-m3','not','monitor']:
            self.assertIn(term,tokens)
        doc=next(self.encoder.embed('ลาพักร้อน'))
        query=next(self.encoder.query_embed('ลาพักร้อน'))
        self.assertEqual(set(doc.indices),set(query.indices))
        self.assertFalse(next(self.encoder.query_embed('!?')).indices.size)

    def test_dictionary_identity_tracks_contents(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'terms.txt'
            path.write_text('อรุณเทคโนโลยี\n')
            before=lexical_identity('bilingual','english',path)
            path.write_text('อรุณเทคโนโลยี\nบัวดิจิทัล\n')
            self.assertNotEqual(before,lexical_identity('bilingual','english',path))
            self.assertEqual(BilingualBM25(CACHE,path).tokens('อรุณเทคโนโลยี'),['อรุณเทคโนโลยี'])

    def test_comparative_retrieval_quality(self):
        from evaluations.compare_lexical import compare

        path = Path(__file__).resolve().parents[1] / 'evaluations/lexical_en_th.json'
        result = compare(json.loads(path.read_text()), CACHE)
        old, new = result['legacy']['summary'], result['bilingual']['summary']
        self.assertGreater(new['thai']['mrr_at_8'], old['thai']['mrr_at_8'])
        self.assertGreater(new['held_out']['recall_at_1'], old['held_out']['recall_at_1'])
        for group in ('english', 'mixed', 'identifiers'):
            self.assertGreaterEqual(new[group]['mrr_at_8'], old[group]['mrr_at_8'])


class DenseFixture:
    def __init__(self):
        self.embeddings=self
        self.inputs=[]

    async def create(self, **kwargs):
        self.inputs.extend(kwargs['input'])
        return SimpleNamespace(data=[SimpleNamespace(index=i,embedding=[1.,0.])
                                     for i,_ in enumerate(kwargs['input'])])

    async def close(self):
        pass


class MigrationTests(unittest.IsolatedAsyncioTestCase):
    async def test_factory_modes_dictionary_rebuild_and_source_integrity(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            articles=root/'articles'; articles.mkdir()
            text='บริษัทอรุณกำหนดให้พนักงานลาพักร้อนได้ปีละสิบวัน'
            (articles/'a.txt').write_text(text)
            settings=Settings('http://unused','local','fake','bge-m3','http://unused',
                              'local',articles,root/'state',bm25_mode='legacy')
            dense=DenseFixture()
            store=KnowledgeStore(settings,logging.getLogger('lexical-test'),dense_client=dense)
            # Share only downloaded resources, never an existing application index.
            from fastembed import SparseTextEmbedding
            store.sparse=SparseTextEmbedding('Qdrant/bm25',cache_dir=str(CACHE))
            store._sparse_identity=lexical_identity('legacy','english')
            try:
                first=await store.ingest()
                store.settings=replace(settings,bm25_mode='bilingual')
                # Seed the adapter to avoid a redundant network download in this temp state.
                store.sparse=BilingualBM25(CACHE)
                store._sparse_identity=lexical_identity('bilingual','english')
                second=await store.ingest()
                self.assertNotEqual(first['fingerprint'],second['fingerprint'])
                self.assertTrue((await store.ingest())['reused'])
                result=await store.search('ลาพักร้อน')
                self.assertEqual(result['chunks'][0]['text'],text)
                self.assertEqual(dense.inputs[:2],[text,text])
                terms=root/'terms.txt'; terms.write_text('อรุณเทคโนโลยี\n')
                store.settings=replace(store.settings,thai_dictionary=terms)
                # Test actual factory on dictionary invalidation, using cached model path.
                from unittest.mock import patch
                with patch('agent_with_tools.plugins.articles.store.BilingualBM25',
                           side_effect=lambda cache,path: BilingualBM25(CACHE,path)):
                    third=await store.ingest()
                    old=store.sparse
                    terms.write_text('อรุณเทคโนโลยี\nบัวดิจิทัล\n')
                    fourth=await store.ingest()
                    self.assertIsNot(old,store.sparse)
                    self.assertNotEqual(third['fingerprint'],fourth['fingerprint'])
                    terms.write_text("เปลี่ยนพจนานุกรม\n")
                    with self.assertRaisesRegex(RuntimeError, "rebuild"):
                        await store.search("ลาพักร้อน")
                    terms.unlink()
                    with self.assertRaises(FileNotFoundError):
                        await store.ingest()
                    self.assertEqual(json.loads(store.manifest_path.read_text())['fingerprint'],fourth['fingerprint'])
                    self.assertEqual(store.qdrant.count(store.active()).count,1)
            finally:
                await store.close()
