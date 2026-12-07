from fastapi.testclient import TestClient

from sentinel.public_app import create_public_app


class Intelligence:
    configured = False


class OCR:
    available = True
    calls = 0
    def read_data_url(self, value):
        if value == 'invalid':
            raise ValueError('bad image')
        self.calls += 1
        return {'status':'completed','text':'圖片辨識測試 7319','engine':'Tesseract','digest':'example','notice':'請核對辨識文字'}


def test_ocr_session_consent_limit_and_no_ai_calls(tmp_path):
    engine = OCR()
    cfg={'PUBLIC_COOKIE_PATH':'/','COMMUNITY_DB_PATH':str(tmp_path/'community.db'),'HANDOFF_DB_PATH':str(tmp_path/'handoff.db')}
    app=create_public_app(cfg,intelligence=Intelligence(),image_ocr=engine)
    with TestClient(app,base_url='https://panoviz.xyz',headers={'Origin':'https://panoviz.xyz','X-ChainGuard-Request':'1'}) as c:
        body={'image':'data:image/png;base64,'+'a'*40000,'consent':True}
        assert c.post('/api/ocr',json=body).status_code == 401
        c.post('/api/session')
        assert c.post('/api/ocr',json={**body,'consent':False}).status_code == 422
        r=c.post('/api/ocr',json=body)
        assert r.status_code == 200 and r.json()['text'].endswith('7319')
        assert engine.calls == 1
        assert c.get('/api/session').json()['analysis'] is None
        assert c.post('/api/ocr',json={'image':'invalid','consent':True}).status_code == 422
        assert c.post('/api/analyze',content='x'*32001).status_code == 413
        assert c.post('/api/ocr',content='x'*6000001).status_code == 413
        assert c.get('/api/health').json()['ocr_available'] is True
