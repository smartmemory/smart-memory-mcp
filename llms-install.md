# Install SmartMemory (guide for AI installers)

SmartMemory is a hosted MCP server. There is nothing to download, build or run.

- Server address: `https://mcp.smartmemory.ai/mcp`
- Transport: streamable HTTP
- Sign-in: OAuth in the browser, or a SmartMemory API key sent as a bearer token
- The user needs a SmartMemory account: https://www.smartmemory.ai/pricing (there is a free plan)

## Before you change anything

1. Read the client's MCP configuration file. If an entry already uses the address above, keep it and go to "Check".
2. If an entry named `smartmemory` points somewhere else, keep it. Add the new entry as `smartmemory_hosted`.
3. Never ask the user to paste a password, token or API key into the chat. The user types it into the file.

## Add the server

Cline (`cline_mcp_settings.json`). Set `type` as shown, because Cline picks an older transport without it:

```json
{
  "mcpServers": {
    "smartmemory": {
      "type": "streamableHttp",
      "url": "https://mcp.smartmemory.ai/mcp",
      "disabled": false
    }
  }
}
```

Then ask the user to authorize the server in the client and sign in with SmartMemory in the browser.

Claude Code:

```bash
claude mcp add --transport http smartmemory https://mcp.smartmemory.ai/mcp
```

Codex CLI:

```bash
codex mcp add smartmemory --url https://mcp.smartmemory.ai/mcp
```

Other clients: see [Client configuration](README.md#client-configuration).

## If browser sign-in does not work

Some clients cannot finish the browser sign-in. Use an API key instead. The user creates it in their SmartMemory account settings, under API keys, and puts it in the file themselves:

```json
{
  "mcpServers": {
    "smartmemory": {
      "type": "streamableHttp",
      "url": "https://mcp.smartmemory.ai/mcp",
      "headers": { "Authorization": "Bearer YOUR_API_KEY" },
      "disabled": false
    }
  }
}
```

## Check

1. Call `whoami`. It shows the account and workspace. Ask the user to confirm both.
2. Nothing has been saved yet. Save a note only when the user asks for one.

## When it fails

| What you see | What to do |
|---|---|
| `401` before sign-in | Expected. Authorize the server in the client. |
| `401` with an API key | The key is wrong or revoked. The user makes a new one. |
| Sign-in page says the client's return address is not allowed | Use the API key route above. |
| No tools after sign-in | Restart or reload the client's MCP servers. |
| Wrong workspace | Call `list_workspaces`, then `switch_workspace`. |
