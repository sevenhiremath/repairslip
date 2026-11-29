import os
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from app import FIELDS, create_app
from voice import parse_note


class ReceiptFlow(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        options = {'COUNTER_SCOPE': 'browser', 'APP_PASSWORD': '', 'SARVAM_API_KEY': '', 'ALLOWED_HOSTS': '*'}
        self.env = patch.dict(os.environ, options)
        self.env.start()
        self.path = self.dir.name + '/counter.sqlite'
        self.client = self.browser()
        self.draft = self.client.post('/api/drafts').json()
        self.url = '/api/drafts/' + self.draft['id']

    def tearDown(self):
        self.client.close()
        self.env.stop()
        self.dir.cleanup()

    def browser(self):
        return TestClient(create_app(self.path), base_url='http://judges.example', headers={'X-RepairSlip': '1'})

    def test_missing_accessories_are_not_assumed(self):
        fields = parse_note('Samsung A14 charging stops sometimes scratch on the back')
        self.assertEqual(fields['device']['value'], 'Samsung A14')
        self.assertEqual(fields['problem']['value'], 'charging stops sometimes')
        self.assertEqual(fields['condition']['value'], 'scratch on the back')
        self.assertEqual(fields['accessories']['status'], 'missing')

    def test_hindi_and_kannada_labelled_notes_preserve_the_spoken_text(self):
        for note in ['मॉडल Samsung A14 समस्या कभी कभी चार्ज नहीं होता', 'ಮಾದರಿ Samsung A14 ಸಮಸ್ಯೆ ಕೆಲವೊಮ್ಮೆ ಚಾರ್ಜ್ ಆಗುವುದಿಲ್ಲ']:
            fields = parse_note(note)
            self.assertEqual(fields['device']['value'], 'Samsung A14')
            self.assertIn(fields['problem']['value'], note)
            self.assertTrue(fields['problem']['value'])
            self.assertEqual(fields['accessories']['status'], 'missing')

    def test_duplicate_labels_need_clarification(self):
        fields = parse_note('Device Samsung. Accessories no charger. Accessories one charger.')
        self.assertEqual(fields['accessories']['status'], 'ambiguous')
        self.assertEqual(fields['accessories']['value'], '')

    def test_preview_keeps_the_original_until_acceptance(self):
        original = self.client.post(self.url + '/text', json={'revision':0,'text':'Device Samsung. Problem not charging. Condition a scratch.'}).json()
        p = self.client.post(self.url + '/text', json={'revision':1,'target':'device','text':'Samsung A14 5G','preview':True}).json()
        self.assertEqual(p['fields']['device']['value'], 'Samsung A14 5G')
        self.assertEqual(self.client.get(self.url).json(), original)
        vals = {k: f['value'] for k,f in original['fields'].items()}; vals['device'] = 'Samsung A14 5G'
        revised = self.client.patch(self.url,json={'revision':1,'values':vals}).json()
        self.assertEqual(revised['fields']['problem'], original['fields']['problem'])
        self.assertEqual(revised['fields']['device']['value'], 'Samsung A14 5G')

    def test_external_hostname_gets_app_without_login_or_env_file(self):
        self.assertEqual(self.client.get('/').status_code,200)
        self.assertTrue(self.client.get('/api/config').json()['authenticated'])
        self.assertEqual(self.client.get('/api/config').json()['mode'],'local')

    def test_other_browsers_cannot_read_or_modify_a_receipt(self):
        vals = dict(zip(FIELDS,['Phone','Not charging','Not inspected','No charger']))
        self.client.patch(self.url,json={'revision':0,'values':vals})
        saved = self.client.post(self.url+'/confirm',headers={'Idempotency-Key':'checked-demo'},json={'revision':1,'reviewed':dict.fromkeys(FIELDS,True)}).json()
        other = self.browser()
        try:
            self.assertEqual(other.get('/api/receipts').json(),[])
            self.assertEqual(other.get(self.url).status_code,404)
            self.assertEqual(other.get('/api/receipts/'+saved['id']).status_code,404)
            self.assertEqual(other.patch(self.url,json={'revision':0,'values':vals}).status_code,404)
        finally: other.close()
