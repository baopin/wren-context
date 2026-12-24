import tempfile
from pathlib import Path
from server import projects as P,storage as S,jobs as J

def test_disable_preserves_and_removes_runtime_context():
    S.init()
    p=P.create("disabled knowledge","duckdb","test")
    pid=p["id"]
    content="# 停用测试标记"
    p=P.knowledge(pid,"sql/example.md",content,P.revision(pid))
    p=P.knowledge(pid,"sql/example.md",content,p["draft_revision"],disabled=True)
    assert next(k for k in p["knowledge"] if k["path"]=="sql/example.md")["disabled"]
    root=P.path_for(pid)
    assert not (root/"knowledge/sql/example.md").exists()
    assert (root/"knowledge/sql/example.md.disabled").read_text()==content
    raw,evidence=J.context(root,"test")
    assert "停用测试标记" not in raw
    assert not any("example.md" in e["source_ref"] for e in evidence)
    p=P.knowledge(pid,"sql/example.md",content,p["draft_revision"],disabled=False)
    assert (root/"knowledge/sql/example.md").read_text()==content
    P.knowledge(pid,"sql/example.md",content,p["draft_revision"],remove=True)
    assert not (root/"knowledge/sql/example.md").exists()

def test_disabled_release_isolation():
    import duckdb
    S.init()
    p=P.create("Knowledge versions","duckdb","test");pid=p["id"];P.configure(pid,{})
    folder=S.DATA/"projects"/pid/"database";folder.mkdir()
    with duckdb.connect(str(folder/"example.duckdb")) as db:
        db.execute("CREATE TABLE example(id INTEGER)")
        db.execute("INSERT INTO example VALUES (1)")
    P.save_yaml(P.path_for(pid)/"models/Example/metadata.yml",{"name":"Example","table_reference":{"catalog":"example","schema":"main","table":"example"},"columns":[{"name":"id","type":"integer"}]})
    content="# 已确认规则版本标记"
    p=P.knowledge(pid,"rules/verified.md",content,P.revision(pid))
    first=P.publish(pid,p["draft_revision"],"test")
    p=P.knowledge(pid,"rules/verified.md",content,P.revision(pid),disabled=True)
    second=P.publish(pid,p["draft_revision"],"test")
    assert first["active_release_id"]!=second["active_release_id"]
    assert "已确认规则版本标记" in J.context(P.path_for(pid,first["active_release_id"]),"q")[0]
    assert "已确认规则版本标记" not in J.context(P.path_for(pid,second["active_release_id"]),"q")[0]


def test_keyword_index_limits_optional_knowledge_and_keeps_rules(tmp_path):
 from server.knowledge_retrieval import build,files,select
 rules=tmp_path/'knowledge/rules'
 notes=tmp_path/'knowledge/glossary'
 rules.mkdir(parents=True);notes.mkdir()
 (rules/'fees.md').write_text('必选规则')
 (notes/'net.md').write_text('净销售额是扣除退款后的金额')
 (notes/'regions.md').write_text('地区划分')
 (tmp_path/'retrieval.yml').write_text('mode: keyword')
 assert build(tmp_path)['state']=='ready'
 raw,keys,method=select(tmp_path,'净销售额',{},'',files(tmp_path))
 assert method=='keyword'
 assert keys==['knowledge/rules/fees.md','knowledge/glossary/net.md']
 assert '地区划分' not in raw


def test_nested_knowledge_folders_are_versioned_and_indexed():
    import pytest
    from server import knowledge_retrieval

    S.init()
    project = P.create("Knowledge folder fixture", "duckdb", "test")
    pid = project["id"]
    original = project["draft_revision"]
    project = P.create_knowledge_folder(pid, "rules/销售规则", original)
    assert "rules/销售规则" in project["knowledge_folders"]
    assert project["draft_revision"] != original
    with pytest.raises(S.Problem) as conflict:
        P.create_knowledge_folder(pid, "rules/stale", original)
    assert conflict.value.status == 409
    with pytest.raises(S.Problem):
        P.create_knowledge_folder(pid, "rules/../escaped", project["draft_revision"])
    path = "rules/销售规则/returns.md"
    project = P.knowledge(pid, path, "销售退货测试规则", project["draft_revision"], create=True)
    with pytest.raises(S.Problem) as duplicate:
        P.knowledge(pid, path, "unexpected overwrite", project["draft_revision"], create=True)
    assert duplicate.value.status == 409
    root = P.path_for(pid)
    reference = "knowledge/" + path
    assert knowledge_retrieval.build(root)["documents"] == 1
    raw, evidence = J.context(root, "退货")
    assert "销售退货测试规则" in raw
    assert any(item["source_ref"] == reference for item in evidence)
    project = P.knowledge(pid, path, "销售退货测试规则", project["draft_revision"], disabled=True)
    assert "rules/销售规则" in project["knowledge_folders"]
    assert reference not in knowledge_retrieval.files(root)
