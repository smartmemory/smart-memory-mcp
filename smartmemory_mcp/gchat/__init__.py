"""Google Chat MCP server (MCP-GOOGLE-CHAT-CONNECTOR-1).

A separate hosted process from the memory server: each user signs in with their own Google
account and every Chat API call is made with that user's token. Design:
smart-memory-ops units/MCP-GOOGLE-CHAT-CONNECTOR-1/design.md.
"""
