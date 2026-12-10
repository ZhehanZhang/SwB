from urllib.parse import quote

import httpx

API = "https://api.github.com/agents/repos"


async def deliver(http: httpx.AsyncClient, repository: str, text: str, headers: dict[str, str]) -> str:
    owner, repo = repository.split("/")
    response = await http.post(
        f"{API}/{quote(owner, safe='')}/{quote(repo, safe='')}/tasks",
        headers={**headers, "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"},
        json={"prompt": text, "create_pull_request": False},
    )
    response.raise_for_status()
    return response.json()["id"]
