"""The products module: the organisation's price catalogue (ADR-0017).

Pins the API contract and the rules behind it:

- everyone signed in reads; admins and managers write (gated at the route,
  platform operators refused like on every tenant route);
- names are unique per organisation ignoring case and spaces, whatever the
  status; the catalogue holds at most 100 products;
- lifecycle is active <-> inactive through the state machine (a no-op is a
  400), every change is versioned, audited and optimistically locked;
- the order is set as a whole (a permutation of the organisation's products);
- delete is a hard delete; a product a quote line points at is refused by the
  database (409, deactivate instead);
- one organisation can neither see nor touch another's products.
"""

import threading
from decimal import Decimal
from uuid import uuid4

import pytest
import sqlalchemy as sa

from app.common import tenancy
from app.common.audit import AuditEvent
from app.common.exceptions import ConflictException
from app.common.security import hash_password
from app.constants.enums import ModuleKey, UserRole
from app.modules.auth.models import User
from app.modules.members.models import OrganisationMembership
from app.modules.owner.models import FIRST_ORGANISATION_ID
from app.modules.products.models import MAX_PRODUCTS, Product
from app.modules.products.schemas import ProductCreate
from app.modules.products.service import ProductService
from tests.conftest import (
    TestingSessionLocal,
    auth_headers,
    create_organisation,
    seed_design_catalogue,
)

API = "/api/v1/products"


def _user(db, role: UserRole, email: str | None = None) -> User:
    user = User(
        email=email or f"{uuid4().hex[:10]}@example.com",
        password_hash=hash_password("Sup3r!Secret"),
        first_name="Test",
        last_name=role.value.title(),
        role=role.value,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def _create(client, headers, name="Alpha", price="10.00", **extra):
    return client.post(
        API, json={"name": name, "usdPrice": price, **extra}, headers=headers
    )


def _product(db, name, price="5.00", position=1, status="active", org=None) -> Product:
    with tenancy.organisation_scope(org or FIRST_ORGANISATION_ID, db):
        product = Product(
            name=name,
            usd_price=Decimal(price),
            position=position,
            status=status,
        )
        db.add(product)
        db.commit()
        db.refresh(product)
    return product


@pytest.fixture
def admin(db):
    return _user(db, UserRole.ADMIN)


@pytest.fixture
def manager(db):
    return _user(db, UserRole.MANAGER)


@pytest.fixture
def member(db):
    return _user(db, UserRole.MEMBER)


def _audit(db, product_id) -> list[AuditEvent]:
    return (
        db.query(AuditEvent)
        .filter(AuditEvent.entity_type == "product", AuditEvent.entity_id == product_id)
        .order_by(AuditEvent.created_at)
        .all()
    )


class TestCreateAndRead:
    def test_create_returns_the_full_product(self, client, db, admin):
        resp = _create(
            client, auth_headers(admin), name="  Plan A  ", description="  Mail  "
        )
        assert resp.status_code == 201, resp.text
        body = resp.json()
        assert body["name"] == "Plan A"
        assert body["description"] == "Mail"
        assert body["usd_price"] == "10.00"
        # Derived on the server, never computed by clients.
        assert body["usd_per_seat_year"] == "120.00"
        assert body["usd_ten_seat_arr"] == "1200.00"
        assert body["status"] == "active"
        assert body["position"] == 1
        assert body["version"] == 1
        assert body["created_by"] == str(admin.id)

        fetched = client.get(f"{API}/{body['id']}", headers=auth_headers(admin))
        assert fetched.status_code == 200
        for volatile in ("created_at", "updated_at"):  # same instant, other zone
            body.pop(volatile)
            assert volatile in fetched.json()
        assert {k: v for k, v in fetched.json().items() if k in body} == body

    def test_new_products_go_to_the_end(self, client, admin):
        positions = [
            _create(client, auth_headers(admin), name=name).json()["position"]
            for name in ("A", "B", "C")
        ]
        assert positions == [1, 2, 3]

    def test_price_field_accepts_snake_case_too(self, client, admin):
        resp = client.post(
            API,
            json={"name": "Snake", "usd_price": "3.50"},
            headers=auth_headers(admin),
        )
        assert resp.status_code == 201
        assert resp.json()["usd_price"] == "3.50"

    def test_blank_description_is_none(self, client, admin):
        resp = _create(client, auth_headers(admin), description="   ")
        assert resp.json()["description"] is None

    @pytest.mark.parametrize(
        "payload",
        [
            {"name": "", "usdPrice": "1.00"},
            {"name": "   ", "usdPrice": "1.00"},
            {"name": "x" * 121, "usdPrice": "1.00"},
            {"name": "A", "usdPrice": "0"},
            {"name": "A", "usdPrice": "-1.00"},
            {"name": "A", "usdPrice": "1.005"},
            {"name": "A", "usdPrice": "10000000000.00"},
            {"name": "A"},
            {"name": "A", "usdPrice": "1.00", "description": "d" * 501},
        ],
    )
    def test_invalid_input_is_rejected(self, client, admin, payload):
        resp = client.post(API, json=payload, headers=auth_headers(admin))
        assert resp.status_code == 422, resp.text

    def test_status_and_position_cannot_be_set_on_create(self, client, admin):
        resp = _create(client, auth_headers(admin), status="inactive", position=9)
        body = resp.json()
        assert resp.status_code == 201
        assert (body["status"], body["position"]) == ("active", 1)

    def test_unknown_product_is_404(self, client, admin):
        assert (
            client.get(f"{API}/{uuid4()}", headers=auth_headers(admin)).status_code
            == 404
        )


class TestUniqueNames:
    @pytest.mark.parametrize("duplicate", ["alpha", "ALPHA", "  Alpha  ", "aLpHa"])
    def test_duplicate_name_is_a_409_on_the_name_field(self, client, admin, duplicate):
        assert _create(client, auth_headers(admin), name="Alpha").status_code == 201
        resp = _create(client, auth_headers(admin), name=duplicate)
        assert resp.status_code == 409
        assert resp.json()["details"]["field"] == "name"

    def test_an_inactive_product_keeps_its_name(self, client, db, admin):
        _product(db, "Alpha", status="inactive")
        assert _create(client, auth_headers(admin), name="alpha").status_code == 409

    def test_rename_onto_another_product_is_a_409(self, client, db, admin):
        _product(db, "Alpha", position=1)
        beta = _product(db, "Beta", position=2)
        resp = client.put(
            f"{API}/{beta.id}?expectedVersion=1",
            json={"name": "ALPHA"},
            headers=auth_headers(admin),
        )
        assert resp.status_code == 409
        assert resp.json()["details"]["field"] == "name"

    def test_renaming_to_its_own_name_in_another_case_is_fine(self, client, db, admin):
        alpha = _product(db, "Alpha")
        resp = client.put(
            f"{API}/{alpha.id}?expectedVersion=1",
            json={"name": "ALPHA"},
            headers=auth_headers(admin),
        )
        assert resp.status_code == 200
        assert resp.json()["name"] == "ALPHA"

    def test_the_database_refuses_a_duplicate_even_without_the_service(self, db):
        _product(db, "Alpha")
        with tenancy.organisation_scope(FIRST_ORGANISATION_ID, db):
            db.add(Product(name=" alpha ", usd_price=Decimal("1"), position=2))
            with pytest.raises(sa.exc.IntegrityError):
                db.flush()
            db.rollback()

    def test_two_organisations_can_use_the_same_name(self, db):
        other = create_organisation(db, "Other", "other")
        _product(db, "Alpha")
        _product(db, "Alpha", org=other.id)


class TestUpdate:
    def test_partial_update_changes_only_what_is_sent(self, client, db, admin):
        product = _product(db, "Alpha", "10.00")
        resp = client.put(
            f"{API}/{product.id}?expectedVersion=1",
            json={"usdPrice": "12.50"},
            headers=auth_headers(admin),
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["name"] == "Alpha"
        assert body["usd_price"] == "12.50"
        assert body["usd_per_seat_year"] == "150.00"
        assert body["version"] == 2
        assert body["updated_by"] == str(admin.id)

    def test_description_can_be_cleared(self, client, db, admin):
        product = _product(db, "Alpha")
        client.put(
            f"{API}/{product.id}?expectedVersion=1",
            json={"description": "Hello"},
            headers=auth_headers(admin),
        )
        resp = client.put(
            f"{API}/{product.id}?expectedVersion=2",
            json={"description": None},
            headers=auth_headers(admin),
        )
        assert resp.status_code == 200
        assert resp.json()["description"] is None

    @pytest.mark.parametrize(
        "payload", [{"name": None}, {"usdPrice": None}, {"name": " "}]
    )
    def test_explicit_null_on_a_required_field_is_a_422(
        self, client, db, admin, payload
    ):
        product = _product(db, "Alpha")
        resp = client.put(
            f"{API}/{product.id}?expectedVersion=1",
            json=payload,
            headers=auth_headers(admin),
        )
        assert resp.status_code == 422

    def test_a_stale_version_is_a_409(self, client, db, admin):
        product = _product(db, "Alpha")
        ok = client.put(
            f"{API}/{product.id}?expectedVersion=1",
            json={"usdPrice": "6.00"},
            headers=auth_headers(admin),
        )
        assert ok.status_code == 200
        stale = client.put(
            f"{API}/{product.id}?expectedVersion=1",
            json={"usdPrice": "7.00"},
            headers=auth_headers(admin),
        )
        assert stale.status_code == 409
        got = client.get(f"{API}/{product.id}", headers=auth_headers(admin)).json()
        assert got["usd_price"] == "6.00"

    def test_expected_version_is_required(self, client, db, admin):
        product = _product(db, "Alpha")
        resp = client.put(
            f"{API}/{product.id}", json={"name": "X"}, headers=auth_headers(admin)
        )
        assert resp.status_code == 422

    def test_a_noop_update_does_not_bump_or_audit(self, client, db, admin):
        product = _product(db, "Alpha", "10.00")
        resp = client.put(
            f"{API}/{product.id}?expectedVersion=1",
            json={"name": "Alpha", "usdPrice": "10.00"},
            headers=auth_headers(admin),
        )
        assert resp.status_code == 200
        assert resp.json()["version"] == 1
        assert _audit(db, product.id) == []

    def test_an_update_is_audited_with_before_and_after(self, client, db, admin):
        product = _product(db, "Alpha", "10.00")
        client.put(
            f"{API}/{product.id}?expectedVersion=1",
            json={"usdPrice": "11.00"},
            headers=auth_headers(admin),
        )
        (event,) = _audit(db, product.id)
        assert event.action == "updated"
        assert event.actor_id == admin.id
        assert event.before["usd_price"] == "10.00"
        assert event.after["usd_price"] == "11.00"
        assert event.after["version"] == 2


class TestLifecycle:
    def test_deactivate_then_activate_bumps_the_version_and_audits(
        self, client, db, admin
    ):
        product = _product(db, "Alpha")
        off = client.post(f"{API}/{product.id}/deactivate", headers=auth_headers(admin))
        assert off.status_code == 200
        assert (off.json()["status"], off.json()["version"]) == ("inactive", 2)
        on = client.post(f"{API}/{product.id}/activate", headers=auth_headers(admin))
        assert (on.json()["status"], on.json()["version"]) == ("active", 3)
        assert [e.action for e in _audit(db, product.id)] == [
            "deactivated",
            "activated",
        ]

    @pytest.mark.parametrize(
        ("status", "action"),
        [("active", "activate"), ("inactive", "deactivate")],
    )
    def test_a_noop_transition_is_a_400_and_changes_nothing(
        self, client, db, admin, status, action
    ):
        product = _product(db, "Alpha", status=status)
        resp = client.post(f"{API}/{product.id}/{action}", headers=auth_headers(admin))
        assert resp.status_code == 400
        db.refresh(product)
        assert product.version == 1
        assert _audit(db, product.id) == []

    def test_lifecycle_of_an_unknown_product_is_404(self, client, admin):
        resp = client.post(f"{API}/{uuid4()}/deactivate", headers=auth_headers(admin))
        assert resp.status_code == 404

    def test_status_is_not_an_update_field(self):
        from app.modules.products.schemas import ProductUpdate

        assert "status" not in ProductUpdate.model_fields
        assert "position" not in ProductUpdate.model_fields


class TestReorder:
    def _three(self, db):
        return [
            _product(db, "A", position=1),
            _product(db, "B", position=2, status="inactive"),
            _product(db, "C", position=3),
        ]

    def test_reorder_sets_positions_one_to_n(self, client, db, admin):
        a, b, c = self._three(db)
        resp = client.put(
            f"{API}/order",
            json={"productIds": [str(c.id), str(a.id), str(b.id)]},
            headers=auth_headers(admin),
        )
        assert resp.status_code == 200, resp.text
        assert [(p["name"], p["position"]) for p in resp.json()] == [
            ("C", 1),
            ("A", 2),
            ("B", 3),
        ]
        listed = client.get(f"{API}?per_page=100", headers=auth_headers(admin)).json()
        assert [p["name"] for p in listed["items"]] == ["C", "A", "B"]

    def test_only_moved_products_are_versioned_and_audited(self, client, db, admin):
        a, b, c = self._three(db)
        client.put(
            f"{API}/order",
            json={"productIds": [str(a.id), str(c.id), str(b.id)]},
            headers=auth_headers(admin),
        )
        for product in (a, b, c):
            db.refresh(product)
        assert (a.version, b.version, c.version) == (1, 2, 2)
        assert _audit(db, a.id) == []
        assert [e.action for e in _audit(db, b.id)] == ["reordered"]

    def test_a_list_that_is_not_a_permutation_is_a_409(self, client, db, admin):
        a, b, c = self._three(db)
        for ids in (
            [a.id, b.id],  # a product is missing
            [a.id, b.id, c.id, uuid4()],  # an unknown product
            [a.id, a.id, b.id],  # a repeat
            [],
        ):
            resp = client.put(
                f"{API}/order",
                json={"productIds": [str(i) for i in ids]},
                headers=auth_headers(admin),
            )
            assert resp.status_code == 409, ids
        db.expire_all()
        assert [p.position for p in (a, b, c)] == [1, 2, 3]

    def test_order_is_not_confused_with_a_product_id(self, client, admin):
        # PUT /order is declared before PUT /{product_id}.
        resp = client.put(
            f"{API}/order", json={"productIds": []}, headers=auth_headers(admin)
        )
        assert resp.status_code == 200
        assert resp.json() == []


class TestDelete:
    def test_an_unreferenced_product_is_deleted_and_audited(self, client, db, admin):
        product = _product(db, "Alpha")
        resp = client.delete(f"{API}/{product.id}", headers=auth_headers(admin))
        assert resp.status_code == 204
        assert (
            client.get(f"{API}/{product.id}", headers=auth_headers(admin)).status_code
            == 404
        )
        assert [e.action for e in _audit(db, product.id)] == ["hard_deleted"]

    def test_managers_may_delete_too(self, client, db, manager):
        product = _product(db, "Alpha")
        assert (
            client.delete(
                f"{API}/{product.id}", headers=auth_headers(manager)
            ).status_code
            == 204
        )

    def test_a_product_a_quote_line_uses_is_a_409(self, client, db, admin):
        from tests.test_products_integration import make_quote

        product = _product(db, "Alpha")
        make_quote(db, product_id=product.id)
        resp = client.delete(f"{API}/{product.id}", headers=auth_headers(admin))
        assert resp.status_code == 409
        assert "deactivate" in resp.json()["error"].lower()
        # The failed delete left the product and the session usable.
        assert (
            client.get(f"{API}/{product.id}", headers=auth_headers(admin)).status_code
            == 200
        )
        assert _audit(db, product.id) == []

    def test_delete_of_an_unknown_product_is_404(self, client, admin):
        resp = client.delete(f"{API}/{uuid4()}", headers=auth_headers(admin))
        assert resp.status_code == 404


class TestAuthorisation:
    def _writes(self, product_id):
        return [
            ("post", API, {"name": "N", "usdPrice": "1.00"}),
            ("put", f"{API}/{product_id}?expectedVersion=1", {"name": "N"}),
            ("put", f"{API}/order", {"productIds": [str(product_id)]}),
            ("post", f"{API}/{product_id}/deactivate", None),
            ("post", f"{API}/{product_id}/activate", None),
            ("delete", f"{API}/{product_id}", None),
        ]

    def test_members_read_but_cannot_write(self, client, db, member):
        product = _product(db, "Alpha")
        headers = auth_headers(member)
        assert client.get(API, headers=headers).status_code == 200
        assert client.get(f"{API}/counts", headers=headers).status_code == 200
        assert client.get(f"{API}/{product.id}", headers=headers).status_code == 200
        for method, url, body in self._writes(product.id):
            resp = getattr(client, method)(
                url, headers=headers, **({"json": body} if body else {})
            )
            assert resp.status_code == 403, (method, url)
        db.refresh(product)
        assert (product.name, product.version) == ("Alpha", 1)

    @pytest.mark.parametrize("role", [UserRole.ADMIN, UserRole.MANAGER])
    def test_admins_and_managers_write(self, client, db, role):
        user = _user(db, role)
        resp = _create(client, auth_headers(user), name=f"By {role.value}")
        assert resp.status_code == 201

    def test_a_forbidden_write_is_refused_before_the_body_is_read(self, client, member):
        resp = client.post(API, json={"nonsense": 1}, headers=auth_headers(member))
        assert resp.status_code == 403

    def test_anonymous_requests_are_refused(self, client):
        assert client.get(API).status_code in (401, 403)

    def test_platform_operators_are_refused_like_on_every_tenant_route(
        self, client, db
    ):
        operator = _user(db, UserRole.PLATFORM_OPERATOR)
        assert _create(client, auth_headers(operator)).status_code == 403

    def test_a_disabled_module_is_a_403(self, client, db, member):
        operator = _user(db, UserRole.PLATFORM_OPERATOR)
        resp = client.patch(
            f"/api/v1/platform/owners/{FIRST_ORGANISATION_ID}/modules/"
            f"{ModuleKey.PRODUCTS.value}",
            json={"enabled": False},
            headers=auth_headers(operator),
        )
        assert resp.status_code == 200, resp.text
        blocked = client.get(API, headers=auth_headers(member))
        assert blocked.status_code == 403
        assert "disabled" in blocked.json()["error"].lower()


class TestListCountsAndSearch:
    @pytest.fixture
    def catalogue(self, db):
        _product(db, "Alpha Mail", position=1)
        _product(db, "Beta Chat", position=2, status="inactive")
        _product(db, "Gamma Mail", position=3)
        with tenancy.organisation_scope(FIRST_ORGANISATION_ID, db):
            db.query(Product).filter(Product.name == "Gamma Mail").update(
                {"description": "100% uptime_guaranteed"}
            )
            db.commit()

    def _names(self, client, headers, **params):
        resp = client.get(API, params=params, headers=headers)
        assert resp.status_code == 200, resp.text
        return [item["name"] for item in resp.json()["items"]]

    def test_default_is_every_status_in_catalogue_order(self, client, admin, catalogue):
        assert self._names(client, auth_headers(admin)) == [
            "Alpha Mail",
            "Beta Chat",
            "Gamma Mail",
        ]

    def test_status_filter(self, client, admin, catalogue):
        h = auth_headers(admin)
        assert self._names(client, h, status="active") == ["Alpha Mail", "Gamma Mail"]
        assert self._names(client, h, status="inactive") == ["Beta Chat"]
        assert len(self._names(client, h, status="all")) == 3

    def test_an_invalid_status_is_rejected(self, client, admin, catalogue):
        resp = client.get(
            API, params={"status": "deleted"}, headers=auth_headers(admin)
        )
        assert resp.status_code == 422

    def test_search_covers_name_and_description(self, client, admin, catalogue):
        h = auth_headers(admin)
        assert self._names(client, h, search="mail") == ["Alpha Mail", "Gamma Mail"]
        assert self._names(client, h, search="uptime") == ["Gamma Mail"]

    @pytest.mark.parametrize(
        ("term", "expected"),
        [
            ("100%", ["Gamma Mail"]),
            ("uptime_g", ["Gamma Mail"]),
            ("%", ["Gamma Mail"]),
            ("_", ["Gamma Mail"]),
        ],
    )
    def test_like_metacharacters_are_literal(
        self, client, admin, catalogue, term, expected
    ):
        assert self._names(client, auth_headers(admin), search=term) == expected

    def test_counts_equal_the_list_per_tab(self, client, admin, catalogue):
        h = auth_headers(admin)
        counts = client.get(f"{API}/counts", headers=h).json()
        assert counts == {
            "all": 3,
            "active": 2,
            "inactive": 1,
            "categories": ["Other"],
        }
        for tab in ("active", "inactive"):
            assert counts[tab] == len(self._names(client, h, status=tab))

    def test_counts_follow_the_search_box(self, client, admin, catalogue):
        counts = client.get(
            f"{API}/counts", params={"search": "mail"}, headers=auth_headers(admin)
        ).json()
        assert counts == {
            "all": 2,
            "active": 2,
            "inactive": 0,
            "categories": ["Other"],
        }

    def test_a_category_narrows_the_list_and_its_counts(self, client, admin, catalogue):
        h = auth_headers(admin)
        assert _create(client, h, name="Setup", category="Services").status_code == 201
        assert self._names(client, h, category="Services") == ["Setup"]
        assert self._names(client, h, category="Services", search="mail") == []
        counts = client.get(
            f"{API}/counts", params={"category": "Services"}, headers=h
        ).json()
        assert counts == {
            "all": 1,
            "active": 1,
            "inactive": 0,
            "categories": ["Other", "Services"],
        }

    def test_paging_and_totals(self, client, admin, catalogue):
        h = auth_headers(admin)
        page = client.get(
            API, params={"per_page": 2, "page": 2, "withTotal": "true"}, headers=h
        ).json()
        assert [i["name"] for i in page["items"]] == ["Gamma Mail"]
        assert page["metadata"]["total"] == 3
        assert client.get(API, params={"per_page": 101}, headers=h).status_code == 422


class TestCap:
    def test_the_hundred_and_first_product_is_a_409(self, client, db, admin):
        with tenancy.organisation_scope(FIRST_ORGANISATION_ID, db):
            db.add_all(
                Product(name=f"P{i}", usd_price=Decimal("1"), position=i)
                for i in range(1, MAX_PRODUCTS + 1)
            )
            db.commit()
        resp = _create(client, auth_headers(admin), name="One too many")
        assert resp.status_code == 409
        assert "100" in resp.json()["error"]

    def test_deleting_one_makes_room(self, client, db, admin):
        with tenancy.organisation_scope(FIRST_ORGANISATION_ID, db):
            db.add_all(
                Product(name=f"P{i}", usd_price=Decimal("1"), position=i)
                for i in range(1, MAX_PRODUCTS + 1)
            )
            db.commit()
            victim = db.query(Product).filter(Product.name == "P50").one()
        client.delete(f"{API}/{victim.id}", headers=auth_headers(admin))
        resp = _create(client, auth_headers(admin), name="Fits now")
        assert resp.status_code == 201
        assert resp.json()["position"] == MAX_PRODUCTS + 1


class TestTenancy:
    def test_another_organisations_products_are_invisible_and_untouchable(
        self, client, db, admin
    ):
        beta = create_organisation(db, "Beta", "beta")
        theirs = _product(db, "Beta Plan", org=beta.id)
        _product(db, "Alpha Plan", position=1)
        h = auth_headers(admin)

        assert client.get(f"{API}/{theirs.id}", headers=h).status_code == 404
        assert (
            client.put(
                f"{API}/{theirs.id}?expectedVersion=1", json={"name": "X"}, headers=h
            ).status_code
            == 404
        )
        assert (
            client.post(f"{API}/{theirs.id}/deactivate", headers=h).status_code == 404
        )
        assert client.delete(f"{API}/{theirs.id}", headers=h).status_code == 404
        assert [p["name"] for p in client.get(API, headers=h).json()["items"]] == [
            "Alpha Plan"
        ]
        assert client.get(f"{API}/counts", headers=h).json()["all"] == 1
        db.expire_all()
        with tenancy.organisation_scope(beta.id, db):
            assert db.get(Product, theirs.id).version == 1

    def test_reorder_cannot_include_another_organisations_product(
        self, client, db, admin
    ):
        beta = create_organisation(db, "Beta", "beta")
        theirs = _product(db, "Beta Plan", org=beta.id)
        mine = _product(db, "Alpha Plan")
        resp = client.put(
            f"{API}/order",
            json={"productIds": [str(mine.id), str(theirs.id)]},
            headers=auth_headers(admin),
        )
        assert resp.status_code == 409

    def test_each_organisation_numbers_its_own_positions(self, client, db, admin):
        beta = create_organisation(db, "Beta", "beta")
        # The same person administers both organisations.
        db.add(
            OrganisationMembership(
                owner_profile_id=beta.id,
                user_id=admin.id,
                role="admin",
                status="active",
            )
        )
        db.commit()
        _create(client, auth_headers(admin), name="One")
        resp = _create(client, auth_headers(admin, beta.id), name="One")
        assert resp.status_code == 201
        assert resp.json()["position"] == 1

    def test_a_product_cannot_be_written_without_an_organisation(self, db):
        tenancy.set_fallback_organisation(None)
        try:
            with pytest.raises(tenancy.TenancyError):
                db.query(Product).all()
        finally:
            tenancy.set_fallback_organisation(FIRST_ORGANISATION_ID)

    def test_writing_a_product_into_another_organisation_is_refused(self, db):
        beta = create_organisation(db, "Beta", "beta")
        db.add(
            Product(
                name="Smuggled",
                usd_price=Decimal("1"),
                position=1,
                owner_profile_id=beta.id,
            )
        )
        with pytest.raises(tenancy.TenancyError):
            db.flush()
        db.rollback()


class TestConcurrency:
    def test_two_simultaneous_creates_of_one_name_yield_one_product(self, db):
        """Create is serialised per organisation: the loser gets a 409, never
        a 500 and never a duplicate."""
        seed_design_catalogue(db)
        barrier = threading.Barrier(2)
        results: list[object] = []

        def worker() -> None:
            session = TestingSessionLocal()
            try:
                with tenancy.organisation_scope(FIRST_ORGANISATION_ID, session):
                    service = ProductService(session, current_user=None)
                    barrier.wait(timeout=10)
                    try:
                        service.create(ProductCreate(name="Race", usdPrice="1.00"))
                        session.commit()
                        results.append("created")
                    except ConflictException:
                        session.rollback()
                        results.append("conflict")
            finally:
                session.close()

        threads = [threading.Thread(target=worker) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=30)

        assert sorted(results) == ["conflict", "created"]
        with tenancy.organisation_scope(FIRST_ORGANISATION_ID, db):
            rows = db.query(Product).filter(Product.name == "Race").all()
            assert len(rows) == 1
            positions = sorted(p.position for p in db.query(Product).all())
        assert positions == list(range(1, len(positions) + 1))


class TestSchema:
    def test_every_product_check_is_enforced_by_the_database(self, db):
        bad_rows = [
            {"name": " ", "usd_price": Decimal("1"), "position": 1},
            {"name": "Zero", "usd_price": Decimal("0"), "position": 1},
            {"name": "Pos", "usd_price": Decimal("1"), "position": 0},
            {
                "name": "Status",
                "usd_price": Decimal("1"),
                "position": 1,
                "status": "deleted",
            },
        ]
        for row in bad_rows:
            with tenancy.organisation_scope(FIRST_ORGANISATION_ID, db):
                # Bypass the ORM name validator: the table must hold on its own.
                values = {
                    "id": uuid4(),
                    "owner_profile_id": FIRST_ORGANISATION_ID,
                    **row,
                }
                with pytest.raises(sa.exc.IntegrityError):
                    db.execute(sa.insert(Product.__table__).values(**values))
                db.rollback()

    def test_no_product_text_search_indexes_or_extensions_are_needed(self):
        names = {index.name for index in Product.__table__.indexes}
        assert names == {
            "uq_products_owner_name",
            "ix_products_owner_status_position",
            "ix_products_owner_profile_id",
        }
