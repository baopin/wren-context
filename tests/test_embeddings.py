import os
import httpx
import pytest
from fastapi.testclient import TestClient
from server import embeddings as E, knowledge_retrieval as K, storage as S
from server.app import app


def test_embedding_settings(monkeypatch):
    with TestClient(app) as client:
        path = "/api/settings/embeddings"
        assert client.get(path).status_code in (401, 403)
        session = client.post("/api/auth/login", json={"name":"admin","password":os.environ["WREN_UI_ADMIN_PASSWORD"]}).json()
        client.headers["X-CSRF-Token"] = session["csrf"]
        config = dict(label="Semantic", model="model-id", base_url="https://example.invalid/v1", api_key="private-demo")
        assert client.put(path+"/semantic", json=config).status_code == 200
        assert "private-demo" not in client.get(path).text
        assert {"id":"semantic","label":"Semantic"} in client.get("/api/home/embeddings").json()
        assert client.put(path+"/semantic",json=dict(config,api_key="",base_url="https://other.invalid")).status_code >= 400
        assert client.put(path+"/semantic",json=dict(config,api_key="",label="Updated")).status_code == 200
        assert E.config("semantic")["api_key"] == "private-demo"
        monkeypatch.setattr(E,"encode",lambda settings, texts:[[1,2,3] for _ in texts])
        assert client.post(path+"/semantic/test").json()["dimensions"] == 3


def test_rank_cache_and_default(tmp_path, monkeypatch):
    root=tmp_path/"project"/"releases"/"r1"
    root.mkdir(parents=True)
    docs={"knowledge/rules/must.md":"always", **{f"knowledge/sql/{i}.md":str(i) for i in range(8)}}
    calls=[]
    def encode(config,texts):
        calls.append(texts)
        return [[1,0] if t in ("7","match") else [0,1] for t in texts]
    monkeypatch.setattr(E,"encode",encode)
    assert K.select(root,"match",{},[],docs)[2]=="full" and not calls
    for revision in ["first","first","changed"]:
        raw, keys, mode=K.select(root,"match",{},[],docs,{"revision":revision})
        assert mode=="embedding" and keys[0]=="knowledge/rules/must.md"
        assert keys[1]=="knowledge/sql/7.md" and len(keys)==6
    assert len(calls)==5 and all("always" not in batch for batch in calls)
    docs["knowledge/sql/1.md"]="new"
    K.select(root,"match",{},[],docs,{"revision":"changed"})
    assert len(calls)==7
    assert K.select(root,"match",{},[],{},{"revision":"first"})[2]=="no_candidates"


def test_protocol(monkeypatch):
    cfg={"base_url":"http://localhost/v1","model":"m"}
    def response(self,url,headers,json):
        assert url.endswith("/v1/embeddings") and json["model"]=="m"
        return httpx.Response(200,json={"data":[{"index":1,"embedding":[0,3]},{"index":0,"embedding":[4,0]}]})
    monkeypatch.setattr(httpx.Client,"post",response)
    assert E.encode(cfg,["one","two"])==[[1,0],[0,1]]
    with pytest.raises(S.Problem):
        E.encode(cfg,["one"])
    monkeypatch.setattr(httpx.Client,"post",lambda *a,**k:httpx.Response(403,text="private-demo"))
    with pytest.raises(S.Problem) as exc:
        E.encode(cfg,["one"])
    assert exc.value.code=="embedding_http" and "private-demo" not in exc.value.message


@pytest.mark.parametrize("value", [[],[0],[float("inf")],[False],["1"],[None]])
def test_invalid_vector(value):
    with pytest.raises(ValueError):
        E.unit(value)
