import os

from fastapi.testclient import TestClient

from server.app import app


def sign_in(client,name,password):
    response = client.post("/api/auth/login",json={"name":name,"password":password})
    assert response.status_code == 200
    identity = response.json()
    client.headers["X-CSRF-Token"] = identity["csrf"]
    return identity


def test_invitation_and_organization_role_are_scoped_and_one_use():
    with TestClient(app) as admin:
        identity = sign_in(admin,"admin",os.environ["WREN_UI_ADMIN_PASSWORD"])
        first = admin.post("/api/organizations",json={"name":"Invitation fixture organization"}).json()["id"]
        second = admin.post("/api/organizations",json={"name":"Other organization for invitation fixture"}).json()["id"]
        org = "/api/organizations/"+first
        invite = "/api/organization-invitations/accept"
        assert admin.patch(org+"/members/"+identity["id"],json={"role":"member"}).status_code == 403
        email,password = "invite-fixture@example.invalid","isolated-invite-password"
        token = admin.post(org+"/invitations",json={"email":email}).json()["token"]
        assert admin.post(invite,json={"token":token,"password":password}).status_code == 409
        guest = TestClient(app)
        assert guest.post(invite,json={"token":token,"password":password}).status_code == 200
        assert guest.post(invite,json={"token":token,"password":password}).status_code == 404
        invited = sign_in(guest,email,password)
        assert invited["role"] == "analyst"
        assert guest.get(org+"/groups").status_code == 403
        assert admin.patch(org+"/members/"+invited["id"],json={"role":"admin"}).status_code == 200
        assert guest.get(org+"/groups").status_code == 200
        assert guest.get("/api/organizations/"+second+"/groups").status_code == 403
        assert guest.post(org+"/groups",json={"name":"Allowed organization group","members":[invited["id"]]}).status_code == 200
        assert guest.patch(org+"/members/"+invited["id"],json={"role":"member"}).status_code == 403
        assert guest.get("/api/auth/users").status_code == 403
        second_invite = admin.post("/api/organizations/"+second+"/invitations",json={"email":email}).json()["token"]
        anonymous = TestClient(app)
        assert anonymous.post(invite,json={"token":second_invite,"password":"unexpected-password"}).status_code == 409
        assert guest.post(invite,json={"token":second_invite}).status_code == 200
        assert guest.get("/api/organizations/"+second+"/groups").status_code == 403
        assert set(item["id"] for item in guest.get("/api/organizations").json()) >= {first,second}
        guest.close()
        anonymous.close()


def test_invitation_grants_only_selected_projects_on_acceptance():
    with TestClient(app) as admin, TestClient(app) as guest:
        sign_in(admin,"admin",os.environ["WREN_UI_ADMIN_PASSWORD"])
        org = admin.post("/api/organizations", json={"name":"Grant test"}).json()["id"]
        def create(name, oid):
            return admin.post("/api/projects", json={"name":name,"organization_id":oid}).json()["id"]
        pid = create("Selected", org)
        other = create("Unselected", org)
        foreign = create("Different organization","default")
        api = "/api/organizations/"+org+"/invitations"
        request = {"email":"isolated-grant@example.invalid", "role":"admin"}
        assert admin.post(api,json={**request, "grants":{foreign:"owner"}}).status_code == 403
        assert admin.post(api,json={**request, "grants":{pid:"admin"}}).status_code == 400
        token = admin.post(api,json={**request, "grants":{pid:"contributor"}}).json()["token"]
        assert guest.post("/api/organization-invitations/accept", json={
            "token":token,"password":"isolated-invite-password"}).status_code == 200
        sign_in(guest,request["email"],"isolated-invite-password")
        assert guest.get("/api/organizations/"+org+"/groups").status_code == 200
        assert guest.get("/api/projects/"+pid).json()["access"]["role"] == "contributor"
        assert guest.get("/api/projects/"+other).status_code in (403,404)
        assert guest.post(api,json={"email":"unapproved-grant@example.invalid",
                                    "grants":{pid:"owner"}}).status_code == 403
