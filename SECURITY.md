# Security policy

## Reporting a vulnerability

Please don't open a public issue for a security problem. Report it privately instead: on the repository's
**Security** tab, choose **Report a vulnerability**.

Include what you found, how to reproduce it, and what someone could do with it. You'll get a reply within a week,
and once it's fixed you're welcome to be credited in the fix.

## Supported versions

Bespoke 3D has no releases yet: fixes go into the latest `main`. Please check the problem still happens there.

## How Bespoke 3D is meant to be used

Knowing what the app is designed to trust helps tell a vulnerability from expected behaviour.

- **It runs on your own computer.** `serve.py` listens on `127.0.0.1` only, for the person sitting at that
  computer. It isn't meant to be put on a network or the internet.
- **Designs are Python programs.** A design, including one from a pack, runs with your permissions when it
  builds. Adding a pack is like installing a program: only add packs from people you trust.
- **Your things stay local.** What you save and import lives in `packs/personal`, which git leaves out.
- **The assistant is the exception, and it's off by default.** Switched on in Settings, it sends what you type and
  the open design's settings to Anthropic. It asks through your own
  Claude Code, which gets no tools (it can't read files or run anything), and Bespoke 3D never sees your sign-in.

## What counts

These are vulnerabilities, and worth reporting:

- Another website, or anyone on the network, being able to reach the local server's API: reading your files,
  importing models, adding packs, or using the assistant (which uses up your Claude plan).
- A pack file writing outside its own folder, or running code before you've seen what it holds and added it.
- An STL, 3MF or pack file that crashes the app in a way someone could use, or makes it read or write files it
  shouldn't.
- Your own things (`packs/personal`, `setup.json`) ending up in a shared pack file without you choosing them.

These aren't, on their own:

- A pack you chose to add doing something harmful. Its designs are code you decided to run (but a pack that
  hides what it holds from the "Add a pack" preview is worth reporting).
- Problems that need someone to already have access to your computer or your account.
- Running the server somewhere other than your own computer, on purpose.
- A known vulnerability in a dependency (CadQuery, three.js and so on): Dependabot watches for those. If it
  affects Bespoke 3D in a way that needs more than an update, do report it.
- Your slicer's own behaviour: report that to Bambu Lab or the OrcaSlicer project.
