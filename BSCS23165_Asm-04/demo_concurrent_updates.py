"""
Optional live demo script.

Start the API first:

    uvicorn app.main:app --reload

Then run this in another terminal:

    python demo_concurrent_updates.py
"""

import asyncio

import httpx


BASE_URL = "http://127.0.0.1:8000"


async def main():
    async with httpx.AsyncClient(base_url=BASE_URL, timeout=10) as client:
        print("\nResetting document...")
        reset_response = await client.post("/test/reset")
        print(reset_response.json())

        print("\nBEFORE FIX: Naive concurrent updates")

        naive_a = client.put(
            "/naive/documents/1",
            json={
                "content": "User A wrote calculus notes",
            },
        )

        naive_b = client.put(
            "/naive/documents/1",
            json={
                "content": "User B wrote physics notes",
            },
        )

        naive_responses = await asyncio.gather(naive_a, naive_b)

        for index, response in enumerate(naive_responses, start=1):
            print(f"Naive response {index}: {response.status_code}")
            print(response.json())

        final_naive_doc = await client.get("/documents/1")
        print("\nFinal document after naive updates:")
        print(final_naive_doc.json())

        print("\nNotice: both naive requests succeeded, but only one user's content remains.")

        print("\nResetting document...")
        reset_response = await client.post("/test/reset")
        print(reset_response.json())

        print("\nAFTER FIX: Optimistic locking concurrent updates")

        doc_seen_by_user_a = await client.get("/documents/1")
        doc_seen_by_user_b = await client.get("/documents/1")

        version_a = doc_seen_by_user_a.json()["version"]
        version_b = doc_seen_by_user_b.json()["version"]

        safe_a = client.put(
            "/safe/documents/1",
            json={
                "content": "User A wrote calculus notes",
                "expected_version": version_a,
            },
        )

        safe_b = client.put(
            "/safe/documents/1",
            json={
                "content": "User B wrote physics notes",
                "expected_version": version_b,
            },
        )

        safe_responses = await asyncio.gather(safe_a, safe_b)

        for index, response in enumerate(safe_responses, start=1):
            print(f"Safe response {index}: {response.status_code}")
            print(response.json())

        final_safe_doc = await client.get("/documents/1")
        print("\nFinal document after safe updates:")
        print(final_safe_doc.json())

        print("\nNotice: one request succeeded and the conflicting request got 409 Conflict.")
        print("This prevents the Lost Update anomaly.")


if __name__ == "__main__":
    asyncio.run(main())