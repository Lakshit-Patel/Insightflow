import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
from insightflow.api import app

class RetailApiTests(unittest.TestCase):
    def test_home(self):
        with TestClient(app) as c:
            self.assertIn('InsightFlow',c.get('/').text)
    def test_filter_validation(self):
        with TestClient(app) as c:
            self.assertEqual(c.get('/api/retail?start=bad').status_code,400)
    @patch('insightflow.retail_app.dashboard')
    def test_filter_forwarding(self,mock):
        mock.return_value={'kpis':{'orders':42}}
        with TestClient(app) as c:
            self.assertEqual(c.get('/api/retail?state=SP').json()['kpis']['orders'],42)
        self.assertEqual(mock.call_args.kwargs['state'],'SP')
    @patch('insightflow.api.answer_question')
    def test_ask_compatibility(self,mock):
        mock.return_value={'answer':'test','route':'data'}
        with TestClient(app) as c:
            self.assertEqual(c.post('/ask',json={'question':'test'}).json()['answer'],'test')
