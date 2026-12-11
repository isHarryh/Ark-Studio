# Copyright (c) 2024-2026, Harry Huang
# @ BSD 3-Clause License
"""End-to-end tests for UniLoom FastAPI REST and SSE endpoints."""

import json
from pathlib import Path

from httpx import ASGITransport, AsyncClient
from uniloom_core.errors import ErrorCode
from uniloom_server.app import ERROR_STATUS_MAP, create_app


def _parse_sse_events(raw_lines: list[str]) -> list[tuple[str, dict[str, object]]]:
    parsed: list[tuple[str, dict[str, object]]] = []
    current_event: str | None = None
    for line in raw_lines:
        if line.startswith("event: "):
            current_event = line.removeprefix("event: ").strip()
        elif line.startswith("data: ") and current_event is not None:
            parsed.append((current_event, json.loads(line.removeprefix("data: "))))
            current_event = None
    return parsed


def test_error_status_map_is_exhaustive() -> None:
    assert set(ERROR_STATUS_MAP.keys()) == set(ErrorCode)


async def test_api_v1_end_to_end_workspace_vfs_and_sse(tmp_path: Path) -> None:
    repo_dir = tmp_path / "self_repo"
    (repo_dir / "assets" / "char").mkdir(parents=True)
    (repo_dir / "assets" / "char" / "texas.ab").write_bytes(b"texas-bundle")
    (repo_dir / "assets" / "bgm.ab").write_bytes(b"bgm-bundle")

    extra_dir = tmp_path / "extra_mount"
    extra_dir.mkdir()
    (extra_dir / "extra_item.ab").write_bytes(b"extra")

    app = create_app()
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client,
    ):
        assert (await client.get("/health")).status_code == 200
        assert "/api/v1/workspaces/open" in (await client.get("/openapi.json")).json()["paths"]

        ws_id = (
            await client.post("/api/v1/workspaces/open", json={"workspace_dir": str(repo_dir), "mount_self": True})
        ).json()["id"]
        assert [w["id"] for w in (await client.get("/api/v1/workspaces")).json()] == [ws_id]

        mount_resp = await client.post(
            f"/api/v1/workspaces/{ws_id}/mounts",
            json={"path": str(extra_dir), "mount_point": "extra", "priority": 5},
        )
        assert mount_resp.status_code == 200
        mount_id = mount_resp.json()["id"]

        dup_resp = await client.post(
            f"/api/v1/workspaces/{ws_id}/mounts",
            json={"path": str(extra_dir), "mount_point": "extra", "priority": 5},
        )
        assert dup_resp.status_code == 409
        assert dup_resp.json()["code"] == ErrorCode.MOUNT_DUPLICATE.value

        scan_resp = await client.post(f"/api/v1/workspaces/{ws_id}/snapshots/scan")
        assert scan_resp.status_code == 202
        job_id = scan_resp.json()["job_id"]

        sse_lines: list[str] = []
        async with client.stream("GET", f"/api/v1/jobs/{job_id}/events") as sse_resp:
            assert sse_resp.status_code == 200
            assert sse_resp.headers["content-type"].startswith("text/event-stream")
            async for line in sse_resp.aiter_lines():
                if line:
                    sse_lines.append(line)

        events = _parse_sse_events(sse_lines)
        assert events[0][0] == "started"
        assert events[-1][0] == "completed"
        assert events[-1][1]["data"]["file_count"] == 3  # type: ignore[index]

        jobs_resp = await client.get("/api/v1/jobs")
        assert jobs_resp.status_code == 200
        assert [j["id"] for j in jobs_resp.json()] == [job_id]

        list_body = (await client.get(f"/api/v1/workspaces/{ws_id}/vfs/list")).json()
        assert [item["name"] for item in list_body["items"]] == ["assets", "extra"]

        tree_resp = await client.get(f"/api/v1/workspaces/{ws_id}/vfs/tree", params={"path": "assets"})
        assert tree_resp.json() == [
            {"name": "char", "path": "assets/char", "has_subdirectories": False, "children_count": 1}
        ]

        search_body = (
            await client.get(f"/api/v1/workspaces/{ws_id}/vfs/search", params={"query": "texas", "field": "name"})
        ).json()
        assert search_body["total"] == 1
        assert search_body["items"][0]["path"] == "assets/char/texas.ab"

        assert (await client.delete(f"/api/v1/workspaces/{ws_id}/mounts/{mount_id}")).status_code == 200
        assert (await client.post("/api/v1/jobs/cleanup")).json()["removed"] == 1
        assert (await client.post(f"/api/v1/workspaces/{ws_id}/close")).status_code == 200
        assert (await client.get(f"/api/v1/workspaces/{ws_id}")).status_code == 404


async def test_api_v1_error_responses(tmp_path: Path) -> None:
    file_not_dir = tmp_path / "plain.txt"
    file_not_dir.write_text("hi", encoding="utf-8")

    app = create_app()
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client,
    ):
        r1 = await client.post(
            "/api/v1/workspaces/open",
            json={"workspace_dir": str(tmp_path / "missing"), "create_if_missing": False},
        )
        assert r1.status_code == 404
        assert r1.json()["code"] == ErrorCode.WORKSPACE_NOT_FOUND.value

        r2 = await client.post("/api/v1/workspaces/open", json={"workspace_dir": str(file_not_dir)})
        assert r2.status_code == 400
        assert r2.json()["code"] == ErrorCode.WORKSPACE_INVALID_PATH.value

        r3 = await client.get("/api/v1/jobs/job_missing/events")
        assert r3.status_code == 404
        assert r3.json()["code"] == ErrorCode.JOB_NOT_FOUND.value
