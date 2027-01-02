# Security

TARS switches things in homes and can let guests in. If you find a way around one of its limits, tell us before you tell
everybody.

**[Report it privately](https://github.com/Timexx/tars/security/advisories/new)**, in English or German. Only the makers
of TARS see it. Say what you did and what was possible afterwards. Leave out names, addresses, keys and passwords.

TARS is made in spare time. You hear back within a week, and when it is fixed the release says so, with your name if you
like.

## Who gets how far

```mermaid
%%{init: {"theme": "base", "themeVariables": {"fontFamily": "Helvetica, Arial", "fontSize": "15px", "lineColor": "#938b7f", "textColor": "#f2efe9", "titleColor": "#f2efe9", "primaryColor": "#3a3834", "primaryTextColor": "#f2efe9", "primaryBorderColor": "#6f695f", "edgeLabelBackground": "#1d1b18"}, "flowchart": {"rankSpacing": 40, "nodeSpacing": 28, "padding": 14, "wrappingWidth": 330, "subGraphTitleMargin": {"top": 8, "bottom": 14}}}}%%
flowchart LR
  accTitle: Who gets how far
  accDescr: You, everybody at home and your AI sign in to Home Assistant. You get everything, everybody at home can use the home, an AI can only read and propose. A guest with a code gets the light of their room through the guest door of TARS, a stranger learns nothing about you or your home.
  you["<b>You</b><br>administrator"]:::outside
  family["<b>Everybody at home</b><br>with a login"]:::outside
  ai["<b>Your AI</b><br>if you want one"]:::outside
  guest["<b>Your guest</b><br>with a code from you"]:::outside
  stranger["<b>A stranger</b>"]:::outside

  subgraph home["Your Home Assistant"]
    login["<b>Sign-in</b><br>of Home Assistant"]:::step
    door["<b>Guest door</b><br>of TARS"]:::step
    all["<b>Everything</b><br>settings, guests, AI"]:::person
    use["<b>Use the home</b><br>no settings"]:::step
    propose["<b>Read and propose</b><br>in TARS, changes nothing"]:::step
    room["<b>Light of their room</b><br>for one to six days"]:::step
    nothing["<b>Nothing</b><br>about you or your home"]:::no
  end

  you --> login
  family --> login
  ai --> login
  guest --> door
  stranger --> door
  login -- you --> all
  login -- "everybody" --> use
  login -- "AI" --> propose
  door -- guest --> room
  door -. stranger .-> nothing
  class home field

  classDef outside fill:#e9dcc8,stroke:#cdb993,color:#241a10,rx:12,ry:12
  classDef step fill:#3a3834,stroke:#6f695f,color:#f2efe9,rx:12,ry:12
  classDef person fill:#ffc58f,stroke:#ffc58f,color:#241a10,rx:12,ry:12
  classDef no fill:#1d1b18,stroke:#938b7f,color:#f2efe9,stroke-dasharray:5 4,rx:12,ry:12
  classDef field fill:#1d1b18,stroke:#4a463f,color:#f2efe9,rx:18,ry:18
```

[Guests](docs/guests.md#how-safe-is-it) and [an AI](docs/ai.md#how-safe-is-it) each have a page that shows every check on
the way, what nobody can prevent, and where to read it in the code. So you can decide for yourself whether it is safe
enough for your home. No independent expert has looked at it yet. If you are one, we would be glad.

Photos and videos of your cameras need a sign-in like everything else. Only the files the TARS page is made of load without
one. They are the same for everybody and say nothing about your home.

## What counts

- Somebody without administrator rights changes or sees the settings of TARS.
- A guest reaches more than the rooms they were given, or still gets in after their stay.
- Something about a home can be seen without signing in.
- An AI does more than suggest settings.
- Something personal ends up in the report under Help.

What Home Assistant itself does is in the hands of [its own team](https://www.home-assistant.io/security/).

## Which version

The latest release. Older ones get no fixes: updating is the fix.
