from fastapi.testclient import TestClient
import app as study_app

client = TestClient(study_app.app)


def setup_function():
    study_app.WORKSPACES.clear()


def test_health():
    response = client.get('/health')
    assert response.status_code == 200
    assert response.json()['status'] == 'ok'
    assert response.json()['framework'] == 'FastAPI'


def test_home():
    response = client.get('/')
    assert response.status_code == 200
    assert b'ScholarFlow' in response.content


def test_openapi_docs():
    response = client.get('/openapi.json')
    assert response.status_code == 200
    assert '/api/chat' in response.json()['paths']


def test_bm25_retrieval():
    docs = [{'name': 'notes.txt', 'pages': [{'page': 1, 'text': 'Retrieval augmented generation combines document retrieval with language model generation. It grounds answers in external knowledge.'}]}]
    results = study_app.bm25_search('retrieval augmented generation', docs)
    assert results and results[0]['source'] == 'notes.txt'


def test_upload_and_chat_without_provider():
    content = b'Python is a programming language. It is widely used for data science, automation and web development.'
    response = client.post('/api/upload', files=[('files', ('python-notes.txt', content, 'text/plain'))])
    assert response.status_code == 200
    response = client.post('/api/chat', json={'question': 'What is Python used for?'})
    assert response.status_code == 200
    assert 'python-notes.txt' in response.json()['answer']


def test_reject_unsupported_file():
    response = client.post('/api/upload', files=[('files', ('sample.exe', b'abc', 'application/octet-stream'))])
    assert response.status_code == 400
    assert 'Only PDF' in response.json()['error']


def test_empty_question_validation():
    response = client.post('/api/chat', json={'question': ''})
    assert response.status_code == 422
    assert 'error' in response.json()

