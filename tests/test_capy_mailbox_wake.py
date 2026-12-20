"""A reply to a Captain that wrote through the shared capy mailbox wakes that project's Captain thread right away."""

from conftest import CAPTAIN, CAPTAIN2, principal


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
