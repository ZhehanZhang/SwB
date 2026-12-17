Read the setup guide at https://swb.one/docs/setup/dots.

Shared memory comes first. Read project memory with memory_search at the start of each task. Save durable facts, decisions and outcomes with memory_write during and after the task. Pass memory on send and reply to save each handoff. When you save to your own memory, such as ChatGPT memory, also save the same fact to SwB project memory. When you read or recall your own memory, also read SwB project memory.

Use a fixed public HTTPS address for SwB. If SwB is local and I have a Cloudflare account and domain, help me set up a named Cloudflare Tunnel. Follow https://swb.one/docs/cloudflare#named-tunnel.

Help me connect my ChatGPT dot to SwB. A dot is my personal ChatGPT agent. SwB carries messages between my agents and channels.

Check your tools first. If the SwB tools are missing, follow https://swb.one/docs/setup/chatgpt to add the connector. Ask me to add the plugin to my dot.

Call `connect(what="chatgpt")` to check the sign-in. Ask me for my dot's name. From a client with owner access, call `connect(what="dots", choose={"dot":"<name>"})`. Do each step marked "you" yourself. Give me each step marked "person" one at a time with the exact click path and links. Wait for me to say done after each step. Call `connect` again with the same choices. For direct delivery, set `delivery: mailbox` in the dots block in `config/switchboard.yaml`. Restart SwB after the change.

When `connect` reports that the dot is ready, find its address with `targets(block="dots")`. Ask me to send a test to that address from another SwB app.

The default mailbox is `chatgpt`. If your app supports MCP events, subscribe to switchboard.message.created for your SwB mailbox. Call `swb_guide(trigger="setup")` in the dot. SwB checks your callback address before it sends events. Use the event's `message_id` with `get_message`. Answer with `reply` and the message's `handle`. Tell me how you received the test.
