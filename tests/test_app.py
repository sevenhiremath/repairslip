import io
import json
import os
import tempfile
import unittest
import wave
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import AsyncMock, patch

import httpx
from fastapi.testclient import TestClient
from app import create_app, FIELDS

HEADERS={'X-RepairSlip':'1'}
VALUES={'device':'Samsung A14','problem':'Not charging','condition':'Not inspected','accessories':'Not checked'}


class AppTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.db=self.tmp.name+'/test.db'
        # External requests are mocked. Avoid inheriting proxy dependencies in unit tests.
        self.env=patch.dict(os.environ,{'COUNTER_SCOPE':'local','APP_PASSWORD':'','SARVAM_API_KEY':'','ALLOWED_HOSTS':'testserver,localhost,127.0.0.1',
          'ALL_PROXY':'','HTTPS_PROXY':'','HTTP_PROXY':'','all_proxy':'','https_proxy':'','http_proxy':''})
        self.env.start()
        self.client=TestClient(create_app(self.db),headers=HEADERS)
        self.draft=self.client.post('/api/drafts').json()

    def tearDown(self):
        self.client.close(); self.env.stop(); self.tmp.cleanup()

    def edit(self,values=None):
        r=self.client.patch('/api/drafts/'+self.draft['id'],json={'revision':self.draft['revision'],'values':values or VALUES})
        self.assertEqual(r.status_code,200,r.text)
        self.draft=r.json()

    def confirm(self,key='test-confirm-key'):
        return self.client.post('/api/drafts/'+self.draft['id']+'/confirm',
          headers={'Idempotency-Key':key},json={'revision':self.draft['revision'],'reviewed':{n:True for n in FIELDS}})

    def test_missing_details_block_save(self):
        self.assertEqual(self.confirm().status_code,422)

    def test_all_fields_must_be_reviewed(self):
        self.edit()
        result=self.client.post('/api/drafts/'+self.draft['id']+'/confirm',headers={'Idempotency-Key':'some-long-key'},
          json={'revision':self.draft['revision'],'reviewed':{'device':True}})
        self.assertEqual(result.status_code,422)

    def test_save_retry_and_persist_after_restart(self):
        self.edit()
        first=self.confirm(); second=self.confirm()
        self.assertEqual(first.status_code,200,first.text)
        self.assertEqual(first.json()['id'],second.json()['id'])
        restarted=TestClient(create_app(self.db),headers=HEADERS)
        self.assertEqual(len(restarted.get('/api/receipts').json()),1)
        self.assertEqual(restarted.get('/api/receipts/'+first.json()['id']).json()['fields']['problem']['value'],'Not charging')
        restarted.close()

    def test_concurrent_confirmations_only_one_receipt(self):
        self.edit()
        with ThreadPoolExecutor(max_workers=4) as pool:
            results=list(pool.map(lambda _:self.confirm(),range(4)))
        self.assertEqual({r.status_code for r in results},{200})
        self.assertEqual(len({r.json()['id'] for r in results}),1)
        self.assertEqual(len(self.client.get('/api/receipts').json()),1)

    def test_reused_key_different_payload_is_conflict(self):
        self.edit(); self.confirm()
        result=self.client.post('/api/drafts/'+self.draft['id']+'/confirm',headers={'Idempotency-Key':'test-confirm-key'},
          json={'revision':999,'reviewed':{n:True for n in FIELDS}})
        self.assertEqual(result.status_code,409)

    def test_stale_edits_rejected(self):
        self.edit()
        result=self.client.patch('/api/drafts/'+self.draft['id'],json={'revision':0,'values':VALUES})
        self.assertEqual(result.status_code,409)

    def test_saved_receipts_cannot_change(self):
        self.edit(); self.confirm()
        result=self.client.patch('/api/drafts/'+self.draft['id'],json={'revision':1,'values':VALUES})
        self.assertEqual(result.status_code,409)
        self.assertEqual(self.confirm('another-save-key').status_code,409)

    def test_guided_text_preserves_negation_and_does_not_fill_other_fields(self):
        text='Charger was not received'
        r=self.client.post('/api/drafts/'+self.draft['id']+'/text',json={'text':text,'target':'accessories','revision':0})
        self.assertEqual(r.status_code,200)
        self.assertEqual(r.json()['fields']['accessories']['value'],text)
        self.assertEqual(r.json()['fields']['condition']['status'],'missing')

    def test_unknown_unlabelled_note_is_left_for_followup_without_a_key(self):
        self.assertFalse(self.client.get('/api/config').json()['cloud_enabled'])
        r=self.client.post('/api/drafts/'+self.draft['id']+'/text',json={'text':'a phone','target':'summary','revision':0})
        self.assertEqual(r.status_code,200)
        self.assertTrue(all(f['status']=='missing' for f in r.json()['fields'].values()))

    def test_cross_origin_and_missing_header_blocked(self):
        self.assertEqual(self.client.post('/api/drafts',headers={'Origin':'https://evil.example'}).status_code,403)
        noheader=TestClient(create_app(self.db))
        self.assertEqual(noheader.post('/api/drafts').status_code,403)
        noheader.close()

    def test_unexpected_host_blocked(self):
        self.assertEqual(self.client.get('/',headers={'Host':'evil.example'}).status_code,400)

    def test_manual_changes_remove_fake_provenance(self):
        r=self.client.post('/api/drafts/'+self.draft['id']+'/text',json={'text':'Phone X','target':'device','revision':0})
        self.draft=r.json(); self.edit()
        self.assertEqual(self.draft['fields']['device']['quote'],'')
        self.assertEqual(self.draft['fields']['device']['source'],'manual')

    def test_password_required_when_configured(self):
        with patch.dict(os.environ,{'APP_PASSWORD':'test-secret'}):
            secured=TestClient(create_app(self.db),headers=HEADERS)
            self.assertEqual(secured.get('/api/receipts').status_code,401)
            self.assertEqual(secured.post('/api/login',json={'password':'wrong'}).status_code,401)
            self.assertEqual(secured.post('/api/login',json={'password':'test-secret'}).status_code,200)
            self.assertEqual(secured.get('/api/receipts').status_code,200)
            secured.close()

    def test_extractor_rejects_unquoted_invention(self):
        fields={n:{'value':'','quote':'','status':'missing'} for n in FIELDS}
        fields['device']={'value':'iPhone 16','quote':'iPhone 16','status':'present'}
        response=httpx.Response(200,json={'choices':[{'message':{'content':json.dumps(fields)}}]})
        with patch.dict(os.environ,{'SARVAM_API_KEY':'test-only'}),patch('httpx.AsyncClient.post',new=AsyncMock(return_value=response)):
            r=self.client.post('/api/drafts/'+self.draft['id']+'/text',json={'text':'My phone','revision':0})
        self.assertEqual(r.status_code,502)
        self.assertEqual(self.client.get('/api/drafts/'+self.draft['id']).json()['revision'],0)

    def test_extractor_accepts_exact_quotes_as_unconfirmed_candidates(self):
        fields={n:{'value':'','quote':'','status':'missing'} for n in FIELDS}
        fields['problem']={'value':'not charging','quote':'not charging','status':'present'}
        response=httpx.Response(200,json={'choices':[{'message':{'content':json.dumps(fields)}}]})
        with patch.dict(os.environ,{'SARVAM_API_KEY':'test-only'}),patch('httpx.AsyncClient.post',new=AsyncMock(return_value=response)):
            r=self.client.post('/api/drafts/'+self.draft['id']+'/text',json={'text':'Phone is not charging','revision':0})
        self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(r.json()['state'],'review')
        self.assertEqual(self.client.get('/api/receipts').json(),[])

    def test_timeout_does_not_change_draft(self):
        with patch.dict(os.environ,{'SARVAM_API_KEY':'test-only'}),patch('httpx.AsyncClient.post',new=AsyncMock(side_effect=httpx.ReadTimeout('test'))):
            r=self.client.post('/api/drafts/'+self.draft['id']+'/text',json={'text':'a phone','revision':0})
        self.assertEqual(r.status_code,504)
        self.assertEqual(self.client.get('/api/drafts/'+self.draft['id']).json()['revision'],0)

    def test_invalid_audio_is_rejected(self):
        with patch.dict(os.environ,{'SARVAM_API_KEY':'test-only'}):
            r=self.client.post('/api/drafts/'+self.draft['id']+'/audio',data={'revision':'0'},files={'audio':('bad.wav',b'not audio','audio/wav')})
        self.assertEqual(r.status_code,422,r.text)

    def test_audio_decoding_and_guided_transcript(self):
        audio=io.BytesIO()
        with wave.open(audio,'wb') as f:
            f.setnchannels(1); f.setsampwidth(2); f.setframerate(16000); f.writeframes(b'\x00\x00'*16000)
        response=httpx.Response(200,json={'transcript':'Charger not received'})
        with patch.dict(os.environ,{'SARVAM_API_KEY':'test-only'}),patch('httpx.AsyncClient.post',new=AsyncMock(return_value=response)):
            r=self.client.post('/api/drafts/'+self.draft['id']+'/audio',data={'revision':'0','target':'accessories','language':'en-IN'},files={'audio':('test.wav',audio.getvalue(),'audio/wav')})
        self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(r.json()['fields']['accessories']['value'],'Charger not received')

    def test_quota_error_is_clear(self):
        with patch.dict(os.environ,{'SARVAM_API_KEY':'test-only'}),patch('httpx.AsyncClient.post',new=AsyncMock(return_value=httpx.Response(402))):
            r=self.client.post('/api/drafts/'+self.draft['id']+'/text',json={'text':'a phone','revision':0})
        self.assertEqual(r.status_code,503)
        self.assertIn('credit',r.json()['detail'])

    def test_malformed_json_is_not_saved(self):
        response=httpx.Response(200,json={'choices':[{'message':{'content':'not json'}}]})
        with patch.dict(os.environ,{'SARVAM_API_KEY':'test-only'}),patch('httpx.AsyncClient.post',new=AsyncMock(return_value=response)):
            r=self.client.post('/api/drafts/'+self.draft['id']+'/text',json={'text':'a phone','revision':0})
        self.assertEqual(r.status_code,502)

if __name__=='__main__':
    unittest.main()
