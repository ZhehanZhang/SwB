"""A reply to a Captain that wrote through the shared capy mailbox wakes that project's Captain thread right away."""

from conftest import CAPTAIN, CAPTAIN2, PROJECT, principal


def captain_texts(capy, jam):
    return [m["text"] for m in capy.messages.get(jam, [])]


async def test_reply_to_capy_mailbox_wakes_the_project_captain_only(amake, capy):
    core, _ = await amake()
    core.projects.create(slug="ohp", name="OHP")
    core.projects.create(slug="other", name="Other")
    core.routes.set(destination="capy", agent=None, project="ohp", target={"captain": CAPTAIN2}, defaults={},
                    allow_override=False, note="", by="owner")
    sender, claude = principal("capy"), principal("claude")
    general_before = captain_texts(capy, CAPTAIN)

    asked = await core.agent_send(sender, to="agent:claude", text="Milestone ready for review.", project="ohp")
    reply = await core.verb(claude, "reply", asked["handle"], text="Review done. Corrections are in the repo.")

    assert reply["delivered"] and reply["fired"] and reply["routine"] == CAPTAIN2
    woke = captain_texts(capy, CAPTAIN2)
    assert len(woke) == 1 and "Review done" in woke[0] and reply["handle"] in woke[0]
    assert captain_texts(capy, CAPTAIN) == general_before
    assert (await core.wake_mailbox(reply["handle"]))["already_fired"]
    assert len(captain_texts(capy, CAPTAIN2)) == 1

    general = await core.agent_send(sender, to="agent:claude", text="No project route here.", project="other")
    quiet = await core.verb(claude, "reply", general["handle"], text="Answer without a project Captain.")
    assert quiet["delivered"] and "fired" not in quiet
    assert captain_texts(capy, CAPTAIN) == general_before and len(captain_texts(capy, CAPTAIN2)) == 1


async def test_reply_wakes_the_bound_sender_thread_before_the_project_route(amake, capy):
    core, _ = await amake()
    core.projects.create(slug="ohp", name="OHP")
    core.routes.set(destination="capy", agent=None, project="ohp", target={"captain": CAPTAIN2}, defaults={},
                    allow_override=False, note="", by="owner")
    sender, claude = principal("capy"), principal("claude")
    own = "jam_SENDER0000000000000000000"
    capy.threads[own] = capy.thread(own, PROJECT, title="Sending Captain")
    general_before, routed_before = captain_texts(capy, CAPTAIN), captain_texts(capy, CAPTAIN2)

    asked = await core.agent_send(sender, to="agent:claude", text="Bound review request.", project="ohp")
    assert await core.bind_capy_thread(sender, asked["handle"], own) == own
    reply = await core.verb(claude, "reply", asked["handle"], text="Bound answer.")
    assert reply["fired"] and reply["routine"] == own
    woke = captain_texts(capy, own)
    assert len(woke) == 1 and "Bound answer" in woke[0] and reply["handle"] in woke[0]
    assert captain_texts(capy, CAPTAIN2) == routed_before and captain_texts(capy, CAPTAIN) == general_before

    later = await core.verb(sender, "reply", reply["handle"], text="Thanks, one more question.")
    assert await core.bind_capy_thread(sender, later["handle"], own) == own
    second = await core.verb(claude, "reply", later["handle"], text="Second answer.")
    assert second["fired"] and second["routine"] == own and len(captain_texts(capy, own)) == 2


async def test_unknown_or_foreign_thread_is_ignored_and_the_project_route_wakes(amake, capy):
    core, _ = await amake()
    core.projects.create(slug="ohp", name="OHP")
    core.routes.set(destination="capy", agent=None, project="ohp", target={"captain": CAPTAIN2}, defaults={},
                    allow_override=False, note="", by="owner")
    sender, claude = principal("capy"), principal("claude")
    routed_before = captain_texts(capy, CAPTAIN2)

    asked = await core.agent_send(sender, to="agent:claude", text="Request with a bad thread.", project="ohp")
    assert await core.bind_capy_thread(sender, asked["handle"], "jam_NOTINTHEORG000000000000") is None
    assert await core.bind_capy_thread(sender, asked["handle"], "not a thread") is None
    assert await core.bind_capy_thread(claude, asked["handle"], CAPTAIN) is None
    assert "capy_thread" not in core.inbox.handle(asked["handle"])["meta"]
    reply = await core.verb(claude, "reply", asked["handle"], text="Fallback answer.")
    assert reply["fired"] and reply["routine"] == CAPTAIN2
    assert len(captain_texts(capy, CAPTAIN2)) == len(routed_before) + 1
