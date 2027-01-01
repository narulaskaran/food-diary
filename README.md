# Food Diary

A food and weight diary that your AI agent fills in for you.

Tell your agent "I had oatmeal and a coffee", or send it a photo. It works out the numbers and logs them, and a web page shows how your day and month are going.

<p>
  <img src="docs/screenshots/demo-desktop.png" alt="A day in the diary, with calorie and weight trends" width="72%">
  <img src="docs/screenshots/demo-phone.png" alt="The same diary on a phone" width="25%">
</p>

It runs on your own computer or home server, works with any agent, and never calls an AI service itself.

## Start it

You need [Docker](https://docs.docker.com/get-started/get-docker/).

```sh
git clone https://github.com/narulaskaran/food-diary.git
cd food-diary
docker compose up -d
```

Open http://localhost:8084 and set your timezone and daily targets.

**Just looking?** Run `docker compose up demo` and open http://localhost:8085. It uses made-up meals and forgets everything when you stop it.

## Connect your agent

Paste this to your agent:

> Install the skill at https://github.com/narulaskaran/food-diary/tree/main/skills/food-diary and use it whenever I tell you what I ate. My diary runs at http://localhost:8084.

Then try: *"I had two eggs on toast for breakfast. How much protein do I have left today?"*

Your agent must be able to reach that address, so apps that run in the cloud won't work.

**Prefer MCP?** Add `http://localhost:8084/mcp` as a streamable HTTP server instead. In Claude Code:

```sh
claude mcp add --transport http food-diary http://localhost:8084/mcp
```

## Good to know

- **There is no password.** Only your own computer can open the diary at first. Never put it on the public internet.
- **Your data stays with you** in one SQLite file, backed up daily.
- **Phone access, backups and updates** are in the [hosting guide](docs/hosting.md). Scripts and smart scales can use the [API](docs/api.md).
