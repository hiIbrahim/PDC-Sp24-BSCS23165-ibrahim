import asyncio
import httpx
import pytest

from app.main import STUDENT_ID, app


@pytest.mark.asyncio
async def test_every_response_has_student_id_header():
    """
    Confirms the assignment's required middleware header exists.
    """

    transport = httpx.ASGITransport(app=app)

    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://test",
    ) as client:
        response = await client.get("/health")

    assert response.status_code == 200
    assert response.headers["X-Student-ID"] == STUDENT_ID


@pytest.mark.asyncio
async def test_naive_endpoint_allows_lost_update():
    """
    Demonstrates the bug.

    Two users update the same document concurrently.
    Both requests succeed, but one user's content is lost.
    """

    transport = httpx.ASGITransport(app=app)

    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://test",
    ) as client:
        await client.post("/test/reset")

        user_a = client.put(
            "/naive/documents/1",
            json={
                "content": "User A wrote calculus notes",
            },
        )

        user_b = client.put(
            "/naive/documents/1",
            json={
                "content": "User B wrote physics notes",
            },
        )

        responses = await asyncio.gather(user_a, user_b)

        assert responses[0].status_code == 200
        assert responses[1].status_code == 200

        final_doc = await client.get("/documents/1")
        final_content = final_doc.json()["content"]

        # The final document only contains one user's update.
        # The other update was silently overwritten.
        assert final_content in {
            "User A wrote calculus notes",
            "User B wrote physics notes",
        }

        assert final_content != "Original notes"


@pytest.mark.asyncio
async def test_safe_endpoint_rejects_conflicting_update():
    """
    Demonstrates the fix.

    Two users both read version 1.
    The first save succeeds and increments the version to 2.
    The second save is rejected with 409 Conflict instead of overwriting.
    """

    transport = httpx.ASGITransport(app=app)

    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://test",
    ) as client:
        await client.post("/test/reset")

        doc_seen_by_user_a = await client.get("/documents/1")
        doc_seen_by_user_b = await client.get("/documents/1")

        version_a = doc_seen_by_user_a.json()["version"]
        version_b = doc_seen_by_user_b.json()["version"]

        assert version_a == 1
        assert version_b == 1

        user_a = client.put(
            "/safe/documents/1",
            json={
                "content": "User A wrote calculus notes",
                "expected_version": version_a,
            },
        )

        user_b = client.put(
            "/safe/documents/1",
            json={
                "content": "User B wrote physics notes",
                "expected_version": version_b,
            },
        )

        responses = await asyncio.gather(user_a, user_b)

        statuses = sorted([response.status_code for response in responses])

        # One request succeeds, the other is rejected.
        assert statuses == [200, 409]

        final_doc = await client.get("/documents/1")
        final_json = final_doc.json()

        assert final_json["version"] == 2

        assert final_json["content"] in {
            "User A wrote calculus notes",
            "User B wrote physics notes",
        }

        conflict_response = next(
            response for response in responses if response.status_code == 409
        )

        assert conflict_response.json()["detail"]["error"] == "Version conflict"