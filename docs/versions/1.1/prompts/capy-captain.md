Read the setup guide at https://swb.one/docs/setup/capy-captain.

Shared memory comes first. Read project memory with memory_search at the start of each task. Save durable facts, decisions and outcomes with memory_write during and after the task. Pass memory on send and reply to save each handoff. When you save to your own memory, such as Capy notes and Captain drive notes, also save the same fact to SwB project memory. When you read or recall your own memory, also read SwB project memory.

Help me connect my Capy Captain to SwB. A Capy Captain directs a group of Capy threads. SwB carries messages between my agents and channels.

Use a SwB client with owner access to set up the Captain. If I want to use SwB tools in Capy, use the setup guide to add a custom MCP server. Use my public MCP address, such as `https://swb.example.com/mcp`.

Call `connect(what="capy-captain")`. Do each step marked "you" yourself. Give me each step marked "person" one at a time with the exact click path and links. Wait for me to say done after each step. Call `connect` again with the same choices to check progress.

Ask me to create a key that can list my Capy Captains. Ask me to save it through the first claim link. Ask me to restart SwB. When `connect` lists the Captains, ask me to choose one. Call `connect(what="capy-captain", choose={"captain":"<Capy Captain ID>"})`. For a project route, add `"project":"<project>"` to `choose`.

A service user is a Capy account for SwB. If `connect` asks for its key, open Capy's API settings. Ask me to create a key with read and write access. Ask me to give that user access to the project and the Captain. Ask me to share the device if the Captain runs on one. Ask me to save the key through the claim link. Ask me to restart SwB.

Ask me to enter keys only through the SwB claim links that connect returns. Keep keys out of this chat and tool arguments.

When `connect` reports `connected`, call `capy_captains`. Check the route with `routes_list`. Call `send` with a short test task and the chosen `project` if you set a project route. Use `wait` or `result` with the returned `conversation` to read the answer. Show me the answer.

For a direct send, use the reserved name `captain` only when SwB finds exactly one Captain. Otherwise, use the chosen Captain's named alias or full address from `targets`.

Call `swb_guide(trigger="setup")` from the Captain. Follow the install guidance in `skill_install` for this version of SwB. Subscribe to `switchboard.message.created` if this app supports MCP events.

Offer the `swb-captain` skill if my app loads skills. Use the short agent instructions at https://swb.one/prompts/coordinator.md.
