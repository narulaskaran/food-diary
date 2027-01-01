# Food Diary

A small self-hosted food and weight diary that any AI agent can write to, with a web page that shows how you are doing.

**Status: in progress.** The server works. The web page, command line tool and agent skill come next. The design is in [PROJECT.md](PROJECT.md).

- **You** tell your agent what you ate, by text or photo.
- **Your agent** works out the numbers and records them through the API, the `food` command or MCP.
- **Food Diary** stores the entries, does the math and shows the result. It never calls a model itself.

It is meant for a laptop or home server. There is no password, so do not expose it to the internet.

## License

[MIT](LICENSE)
