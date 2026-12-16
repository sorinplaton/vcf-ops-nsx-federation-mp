"""1.15.0: a credential of its own for the second Global Manager and for chosen locations.

The fake NSX refuses a manager's calls with HTTP 403 unless the adapter presents the account that manager
accepts (`nsx.accounts`), so a location or a Global Manager is only collected with the right user name and
password."""
import pytest

from conftest import GM_HOSTS, instance, run

LM_A, LM_B = "192.0.2.2", "192.0.2.6"  # the Local Managers of site-a-wld01 and site-a-wld03 in the fixture
BOTH = {"site-a-wld01": 1, "site-a-wld03": 1}
USERS = "/api/v1/node/users"


def reached(r):
    return {name: o["m"]["connectivity|collector_reachable"] for name, o in r["location"].items()}


def unreachable_gms(r):
    return next(iter(r["federation"].values()))["m"]["global_managers|global_managers_unreachable"]


def rename_account(nsx, host, name):
    next(u for u in nsx.data[host][USERS]["results"] if u["username"] == "audit")["username"] = name


# ---- Local Managers -------------------------------------------------------------------------------------------
@pytest.mark.parametrize("slot", ["lm2", "lm3", "lm4"])
def test_a_location_is_collected_with_the_password_of_its_own_credential(nsx, slot):
    nsx.accounts[LM_B] = ("audit", "pw-b")
    assert reached(run()) == {"site-a-wld01": 1, "site-a-wld03": 0}
    r = run(credential={slot + "_locations": "site-a-wld03", slot + "_password": "pw-b"})
    assert reached(r) == BOTH


def test_each_location_can_have_a_different_password(nsx):
    nsx.accounts[LM_A] = ("audit", "pw-a")
    nsx.accounts[LM_B] = ("audit", "pw-b")
    r = run(credential={"lm2_locations": "site-a-wld01", "lm2_password": "pw-a",
                        "lm3_locations": "site-a-wld03", "lm3_password": "pw-b"})
    assert reached(r) == BOTH


def test_a_location_that_is_not_listed_keeps_the_shared_local_manager_credential(nsx):
    nsx.accounts[LM_A] = ("lm-audit", "pw-lm")
    nsx.accounts[LM_B] = ("lm-audit", "pw-b")  # same user name as the shared credential, another password
    r = run(credential={"lm_username": "lm-audit", "lm_password": "pw-lm",
                        "lm2_locations": "site-a-wld03", "lm2_password": "pw-b"})
    assert reached(r) == BOTH


def test_a_location_credential_can_have_its_own_user_name(nsx):
    nsx.accounts[LM_B] = ("svc-b", "pw-b")
    r = run(credential={"lm2_locations": "site-a-wld03", "lm2_username": "svc-b", "lm2_password": "pw-b"})
    assert reached(r) == BOTH


def test_a_location_credential_without_a_password_uses_the_shared_password(nsx):
    nsx.accounts[LM_B] = ("svc-b", "x")  # "x" is the password of the account in these tests
    r = run(credential={"lm2_locations": "site-a-wld03", "lm2_username": "svc-b"})
    assert reached(r) == BOTH


@pytest.mark.parametrize("names", ["site-a-wld01;site-a-wld03", " site-a-wld01 , site-a-wld03 ", "site-a-wld03;site-a-wld01;"])
def test_one_credential_can_serve_several_locations(nsx, names):
    nsx.accounts[LM_A] = nsx.accounts[LM_B] = ("audit", "pw-2")
    r = run(credential={"lm2_locations": names, "lm2_password": "pw-2"})
    assert reached(r) == BOTH


def test_the_password_expiry_of_a_location_is_read_for_the_user_name_of_its_credential(nsx):
    nsx.accounts[LM_B] = ("svc-b", "pw-b")
    rename_account(nsx, LM_B, "svc-b")
    r = run(credential={"lm2_locations": "site-a-wld03", "lm2_username": "svc-b", "lm2_password": "pw-b"})
    assert r["location"]["site-a-wld03"]["p"]["password_expiry"] == "svc-b: expires in 35 day(s) (90-day policy, changed 55 day(s) ago)"
    assert r["location"]["site-a-wld01"]["p"]["password_expiry"] == "audit: expires in 35 day(s) (90-day policy, changed 55 day(s) ago)"


# ---- Global Managers ------------------------------------------------------------------------------------------
def test_the_second_global_manager_is_read_with_its_own_credential(nsx):
    nsx.accounts[GM_HOSTS[0]] = ("audit", "x")
    nsx.accounts[GM_HOSTS[1]] = ("audit", "pw-gm2")
    assert unreachable_gms(run()) == 1
    assert unreachable_gms(run(credential={"gm2_password": "pw-gm2"})) == 0


def test_the_second_credential_goes_to_the_second_address_of_the_account(nsx):
    nsx.accounts[GM_HOSTS[1]] = ("audit", "x")
    nsx.accounts[GM_HOSTS[0]] = ("audit", "pw-gm2")
    r = run(gm_hosts=[GM_HOSTS[1], GM_HOSTS[0]], credential={"gm2_password": "pw-gm2"})
    assert unreachable_gms(r) == 0


def test_the_second_global_manager_can_have_its_own_user_name(nsx):
    nsx.accounts[GM_HOSTS[1]] = ("svc-gm2", "pw-gm2")
    rename_account(nsx, GM_HOSTS[1], "svc-gm2")
    r = run(credential={"gm2_username": "svc-gm2", "gm2_password": "pw-gm2"})
    assert unreachable_gms(r) == 0
    by_mode = {g["p"]["mode"]: g["p"]["password_expiry"] for g in r["global_manager"].values()}
    assert by_mode == {"ACTIVE": "audit: expires in 85 day(s) (90-day policy, changed 5 day(s) ago)",
                       "STANDBY": "svc-gm2: expires in 85 day(s) (90-day policy, changed 5 day(s) ago)"}


def test_the_connection_test_uses_the_credential_of_each_global_manager(nsx):
    import adapter
    nsx.accounts[GM_HOSTS[0]] = ("audit", "x")
    nsx.accounts[GM_HOSTS[1]] = ("audit", "pw-gm2")
    assert GM_HOSTS[1] in (adapter.test(instance()).get_json().get("errorMessage") or "")
    assert not adapter.test(instance(credential={"gm2_password": "pw-gm2"})).get_json().get("errorMessage")


# ---- the form in VCF Operations -------------------------------------------------------------------------------
def test_an_account_made_before_these_fields_still_works(nsx):
    """Every added field is optional: a credential with the two fields of an older pack is still complete."""
    import adapter
    cred = next(c for c in adapter.get_adapter_definition().to_json()["credential_types"] if c["key"] == "nsx_credential")
    required = sorted(f["key"] for f in cred["fields"] if f["required"])
    assert required == ["password", "username"]
    assert reached(run()) == BOTH


def test_every_password_field_is_masked():
    import adapter
    cred = next(c for c in adapter.get_adapter_definition().to_json()["credential_types"] if c["key"] == "nsx_credential")
    masked = sorted(f["key"] for f in cred["fields"] if f["password"])
    assert masked == ["gm2_password", "lm2_password", "lm3_password", "lm4_password", "lm_password", "password"]
