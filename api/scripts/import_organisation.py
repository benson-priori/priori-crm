"""Import another deployment's organisation into this database (ADR-0015).

Before organisations were plural, each customer ran its own deployment
(Veripay is the second one). This script moves one such deployment into this
database as a new organisation, so both run on one deployment:

1. Restore the other deployment's dump into a scratch database and migrate it
   to the same Alembic revision as this database (``alembic upgrade head``).
   The tenancy migration assigns all of its records to its first
   organisation.
2. Run this script with that scratch database as ``--source``::

       python -m scripts.import_organisation \\
           --source postgresql://user:pass@host/veripay_import \\
           --slug veripay --manifest veripay-import.json

   Add ``--dry-run`` first: everything runs and is counted, then rolled back.
3. Copy the other deployment's uploads directory (or bucket) into this one's
   without overwriting. Storage keys are copied unchanged and never collide:
   every key carries a random or record-unique part.

What it does, in one transaction on this database:

- creates the organisation (a new id; ``--slug``, ``--name``), copying the
  source profile (name, address, logo and icon keys, tax details);
- people are matched by email: an address that already has an account here
  keeps it (their password and preferences here win) and gains a membership
  with their role in the source; everyone else is copied with their
  password, so they sign in as before. Platform operators are not copied;
- copies every business record, the settings, their history, module
  entitlements, audit events and the email outbox, re-pointing the
  organisation and people;
- continues each numbering sequence where the source left it.

The manifest records the source and new organisation ids, the revision, the
row counts and ``"multi_tenant": true``, the format of this database.
"""

import argparse
import json
import logging
import re
import sys
import uuid
from datetime import UTC, datetime
from typing import Any

import sqlalchemy as sa
from sqlalchemy.engine import Connection, Engine

logger = logging.getLogger("import_organisation")

MANIFEST_FORMAT = "priori-organisation-import/1"

#: Columns that hold a person's id (users.id), with or without a foreign key.
PERSON_COLUMNS = frozenset(
    {
        "owner_id",
        "author_id",
        "actor_id",
        "created_by",
        "updated_by",
        "invited_by",
        "uploaded_by",
        "recorded_by",
        "approved_by",
        "user_id",
    }
)
#: Tables not copied: handled separately, or sign-in secrets that expire.
SPECIAL_TABLES = frozenset(
    {
        "owner_profiles",
        "users",
        "user_preferences",
        "organisation_memberships",
        "reference_sequences",
        "otp_codes",
        "password_reset_tokens",
    }
)
#: Owner profile columns never copied onto the new organisation.
PROFILE_SKIP = frozenset(
    {"id", "slug", "status", "created_at", "updated_at", "settings_version"}
)
_SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{0,38}[a-z0-9]$")


class ImportRefused(RuntimeError):
    """The import cannot run as asked; nothing was changed."""


def _engine(url: str) -> Engine:
    # Row-level security binds both sides; the import works across
    # organisations by design, like a migration.
    return sa.create_engine(url, connect_args={"options": "-c app.rls_bypass=on"})


def _revision(connection: Connection) -> str | None:
    """The Alembic revision (None for a schema built from the models)."""
    if (
        connection.execute(sa.text("SELECT to_regclass('alembic_version')")).scalar()
        is None
    ):
        return None
    return connection.execute(
        sa.text("SELECT version_num FROM alembic_version")
    ).scalar()


def _source_organisation(source: Connection, wanted: uuid.UUID | None) -> sa.Row:
    rows = source.execute(
        sa.text("SELECT * FROM owner_profiles ORDER BY created_at")
    ).all()
    if wanted is not None:
        rows = [row for row in rows if row.id == wanted]
    if len(rows) != 1:
        raise ImportRefused(
            "The source must hold exactly one organisation; pass "
            "--source-organisation to choose one."
            if rows
            else "The source has no such organisation."
        )
    return rows[0]


def _merge_people(
    source: Connection,
    target: Connection,
    metadata: sa.MetaData,
    source_org: uuid.UUID,
    new_org: uuid.UUID,
    counts: dict[str, int],
) -> dict[uuid.UUID, uuid.UUID | None]:
    """Map every source person to one here, copying the ones not here yet."""
    users = metadata.tables["users"]
    memberships = metadata.tables["organisation_memberships"]
    preferences = metadata.tables["user_preferences"]

    mapping: dict[uuid.UUID, uuid.UUID | None] = {}
    new_people: set[uuid.UUID] = set()
    for person in source.execute(sa.select(users)).mappings():
        if person["role"] == "platform_operator":
            mapping[person["id"]] = None
            continue
        existing = target.execute(
            sa.select(users.c.id).where(
                sa.func.lower(users.c.email) == person["email"].lower()
            )
        ).scalar()
        if existing is not None:
            mapping[person["id"]] = existing
            counts["people_matched"] = counts.get("people_matched", 0) + 1
            continue
        values = dict(person)
        taken = target.execute(
            sa.select(users.c.id).where(users.c.id == values["id"])
        ).scalar()
        if taken is not None:
            values["id"] = uuid.uuid4()
        target.execute(users.insert().values(**values))
        mapping[person["id"]] = values["id"]
        new_people.add(values["id"])
        counts["people_copied"] = counts.get("people_copied", 0) + 1

    for membership in source.execute(
        sa.select(memberships).where(memberships.c.owner_profile_id == source_org)
    ).mappings():
        person = mapping.get(membership["user_id"])
        if person is None:
            continue
        values = dict(membership)
        values["owner_profile_id"] = new_org
        values["user_id"] = person
        values["invited_by"] = mapping.get(values.get("invited_by"))
        target.execute(memberships.insert().values(**values))
        counts["organisation_memberships"] = (
            counts.get("organisation_memberships", 0) + 1
        )

    for preference in source.execute(sa.select(preferences)).mappings():
        person = mapping.get(preference["user_id"])
        if person is None or person not in new_people:
            continue
        values = dict(preference)
        values["user_id"] = person
        default_org = (values.get("value") or {}).get("default_organisation_id")
        if default_org and str(default_org) == str(source_org):
            values["value"] = {
                **values["value"],
                "default_organisation_id": str(new_org),
            }
        target.execute(preferences.insert().values(**values))
        counts["user_preferences"] = counts.get("user_preferences", 0) + 1
    return mapping


def _remap_settings(value: Any, people: dict[uuid.UUID, uuid.UUID | None]) -> Any:
    """Sales Desk targets are keyed by person; re-key them."""
    if not isinstance(value, dict) or "rep_targets" not in value:
        return value
    targets = {}
    for key, amount in (value.get("rep_targets") or {}).items():
        try:
            person = people.get(uuid.UUID(str(key)))
        except ValueError:
            continue
        if person is not None:
            targets[str(person)] = amount
    return {**value, "rep_targets": targets}


def import_organisation(
    source_engine: Engine,
    target_engine: Engine,
    *,
    slug: str,
    name: str | None = None,
    source_organisation: uuid.UUID | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Copy one organisation from ``source_engine`` into ``target_engine``.

    Returns the manifest. With ``dry_run`` everything runs and is counted,
    then rolled back.
    """
    import app.main  # noqa: F401  (registers every model)
    from app.common.database import Base

    slug = slug.strip().lower()
    if not _SLUG.match(slug):
        raise ImportRefused(
            "The slug must be 2 to 40 lower-case letters, digits and hyphens."
        )
    metadata = Base.metadata
    counts: dict[str, int] = {}

    with source_engine.connect() as source, target_engine.connect() as target:
        source_revision, target_revision = _revision(source), _revision(target)
        if source_revision != target_revision:
            raise ImportRefused(
                f"Migrate the source to this database's revision first "
                f"(source {source_revision}, here {target_revision})."
            )
        profile = _source_organisation(source, source_organisation)
        source_org = profile.id

        target.rollback()  # end the read above; the import is one transaction
        transaction = target.begin()
        try:
            profiles = metadata.tables["owner_profiles"]
            if target.execute(
                sa.select(profiles.c.id).where(profiles.c.slug == slug)
            ).scalar():
                raise ImportRefused(f"The slug '{slug}' is already taken here.")
            new_org = uuid.uuid4()
            values = {
                key: value
                for key, value in profile._mapping.items()
                if key not in PROFILE_SKIP and key in profiles.c
            }
            values.update(id=new_org, slug=slug, status="active")
            if name:
                values["full_name"] = name.strip()
            target.execute(profiles.insert().values(**values))

            people = _merge_people(
                source, target, metadata, source_org, new_org, counts
            )

            # Foreign keys to a table copied later (a cycle, e.g. purchase
            # order documents and payments) are set once both rows exist.
            deferred: list[tuple[sa.Table, str, Any, dict[str, Any]]] = []
            order = [table.name for table in metadata.sorted_tables]
            for table in metadata.sorted_tables:
                if table.name in SPECIAL_TABLES:
                    continue
                if "owner_profile_id" not in table.c:
                    continue
                later = {
                    column.name
                    for column in table.columns
                    for fk in column.foreign_keys
                    if order.index(fk.column.table.name) > order.index(table.name)
                }
                rows = source.execute(
                    sa.select(table).where(table.c.owner_profile_id == source_org)
                ).mappings()
                batch = []
                for row in rows:
                    values = dict(row)
                    values["owner_profile_id"] = new_org
                    for column in PERSON_COLUMNS & values.keys():
                        if values[column] is not None:
                            values[column] = people.get(values[column])
                    if (
                        table.name == "audit_events"
                        and values.get("entity_id") in people
                        and people[values["entity_id"]] is not None
                    ):
                        values["entity_id"] = people[values["entity_id"]]
                    if table.name == "organisation_settings":
                        values["value"] = _remap_settings(values["value"], people)
                    for column in later:
                        if values.get(column) is not None:
                            pk = {
                                c.name: values[c.name]
                                for c in table.primary_key.columns
                            }
                            deferred.append((table, column, values[column], pk))
                            values[column] = None
                    batch.append(values)
                if batch:
                    target.execute(table.insert(), batch)
                counts[table.name] = len(batch)
            for table, column, value, pk in deferred:
                target.execute(
                    table.update()
                    .where(
                        *(table.c[key] == key_value for key, key_value in pk.items())
                    )
                    .values({column: value})
                )

            prefix = f"{source_org}:"
            for scope_key, last_value in source.execute(
                sa.text(
                    "SELECT scope_key, last_value FROM reference_sequences "
                    "WHERE scope_key LIKE :prefix"
                ),
                {"prefix": f"{prefix}%"},
            ).all():
                target.execute(
                    sa.text(
                        "INSERT INTO reference_sequences (scope_key, last_value) "
                        "VALUES (:key, :value) ON CONFLICT (scope_key) DO UPDATE "
                        "SET last_value = GREATEST(reference_sequences.last_value, "
                        "EXCLUDED.last_value)"
                    ),
                    {
                        "key": f"{new_org}:{scope_key[len(prefix) :]}",
                        "value": last_value,
                    },
                )
                counts["reference_sequences"] = counts.get("reference_sequences", 0) + 1

            manifest = {
                "format": MANIFEST_FORMAT,
                "multi_tenant": True,
                "revision": target_revision,
                "source_organisation_id": str(source_org),
                "organisation_id": str(new_org),
                "slug": slug,
                "name": target.execute(
                    sa.select(profiles.c.full_name).where(profiles.c.id == new_org)
                ).scalar(),
                "dry_run": dry_run,
                "imported_at": datetime.now(UTC).isoformat(),
                "counts": dict(sorted(counts.items())),
            }
            if dry_run:
                transaction.rollback()
            else:
                transaction.commit()
        except Exception:
            transaction.rollback()
            raise
    return manifest


def _parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Import another deployment's organisation into this database."
    )
    parser.add_argument("--source", required=True, help="Source database URL")
    parser.add_argument(
        "--target",
        help="Target database URL (default: this deployment's DATABASE_URL)",
    )
    parser.add_argument("--slug", required=True, help="Slug of the new organisation")
    parser.add_argument("--name", help="Name of the new organisation (default: source)")
    parser.add_argument(
        "--source-organisation",
        type=uuid.UUID,
        help="Organisation to copy when the source holds several",
    )
    parser.add_argument("--manifest", help="Write the manifest to this JSON file")
    parser.add_argument(
        "--dry-run", action="store_true", help="Run and count, then roll back"
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    args = _parse_args(argv if argv is not None else sys.argv[1:])
    from app.lib.config import settings

    target_url = args.target or str(settings.DATABASE_URL)
    try:
        manifest = import_organisation(
            _engine(args.source),
            _engine(target_url),
            slug=args.slug,
            name=args.name,
            source_organisation=args.source_organisation,
            dry_run=args.dry_run,
        )
    except ImportRefused as exc:
        logger.error("Import refused: %s", exc)
        return 2
    text = json.dumps(manifest, indent=2)
    if args.manifest:
        with open(args.manifest, "w", encoding="utf-8") as handle:
            handle.write(text + "\n")
    # The report is the script's output, whatever the app's log level.
    print(text)
    print(
        ("Dry run rolled back" if args.dry_run else "Imported")
        + ". Now copy the source uploads into this deployment's storage "
        "without overwriting (keys are unchanged)."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
