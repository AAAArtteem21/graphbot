import uuid

from sqlalchemy import delete

from app.models.graph import Entity
from app.services.importing import entity_row, upsert_entities

TEST_DOMAIN = "_test_importing"


async def test_upsert_entities_updates_existing_external_id(session):
    external_id = f"catalog:{uuid.uuid4().hex}"
    first_row = entity_row(
        TEST_DOMAIN, "book", "Original title", external_id, {"publisher": "First"}
    )
    updated_row = entity_row(
        TEST_DOMAIN, "book", "Updated title", external_id, {"publisher": "Second"}
    )

    try:
        first_ids = await upsert_entities(session, [first_row])
        await session.commit()
        updated_ids = await upsert_entities(session, [updated_row])
        await session.commit()

        assert updated_ids[external_id] == first_ids[external_id]
        entity = await session.get(Entity, first_ids[external_id], populate_existing=True)
        assert entity.name == "Updated title"
        assert entity.properties == {"publisher": "Second"}
    finally:
        await session.rollback()
        await session.execute(delete(Entity).where(Entity.domain == TEST_DOMAIN))
        await session.commit()
