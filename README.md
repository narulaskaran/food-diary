# Food Diary

A food and weight diary that your AI agent fills in for you.

Tell your agent "I had oatmeal and a coffee", or send it a photo. It works out the numbers and logs them. You get a page that shows how your day and your month are going.

![A day in the diary, with calorie and weight trends](docs/screenshots/demo-desktop.png)

It runs on your own computer or home server, works with any agent, and never calls an AI service itself.

## Start it

You need [Docker](https://docs.docker.com/get-started/get-docker/).

```sh
git clone https://github.com/narulaskaran/food-diary.git
cd food-diary
docker compose up -d
```

Open http://localhost:8084 and set your timezone and daily targets.

**Just looking?** Run `docker compose up demo` and open http://localhost:8085. It is filled with made-up meals and forgets everything when you stop it.

## Connect your agent

Paste this to your agent:

> Install the skill at https://github.com/narulaskaran/food-diary/tree/main/skills/food-diary and use it whenever I tell you what I ate. My diary runs at http://localhost:8084.

The skill teaches it to log, look up, estimate and correct. Your agent needs to be able to run a command or call a web API, and to reach the address you give it.

**Does your agent use MCP?** Add `http://localhost:8084/mcp` as a streamable HTTP server instead. In Claude Code:

```sh
claude mcp add --transport http food-diary http://localhost:8084/mcp
```

Apps that connect from the cloud cannot reach it, because the diary is not on the internet.

Then try: *"I had two eggs on toast for breakfast. How much protein do I have left today?"*

<img src="docs/screenshots/demo-phone.png" alt="The same diary on a phone" width="300">

## Good to know

**There is no password.** Anyone who can open the page can read and change your diary. Out of the box, only your own computer can. To use it from your phone, see [docs/hosting.md](docs/hosting.md). Never put it on the public internet.

**Your data stays with you.** Everything is in one SQLite file in a Docker volume. The diary saves a copy every day and keeps the last 14. [Backups and moving](docs/hosting.md#backups)

**Made a mistake?** Delete an entry on the page and press Undo if you did not mean to. Ask your agent to fix anything else.

**Log weight from anywhere.** A smart scale or a script can send readings with one [API call](docs/api.md#weight).

## More

- [Hosting](docs/hosting.md): phone access, backups, updates
- [API](docs/api.md): for scripts, shortcuts and your own tools
- [Design](PROJECT.md) and [how to contribute](AGENTS.md)

[MIT licensed](LICENSE)
