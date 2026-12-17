# Elfie, the Secret Santa Agent

One organiser brings the whole group. Hire the agent in ASI:One, create
a group, share one short code, and every participant joins in chat with
a wishlist. The agent secretly assigns Santas, suggests gifts matched
to each wishlist and budget, nudges the late ones, and reveals everyone
after the exchange with a card worth posting. Each participant is a
future organiser, so distribution is built into the product.

Built for Merry Shipmas. Fetch.ai main challenge, Get your agent hired.
Nebius and Shelled AI power-ups.

## Score pass additions

Say demo and Elfie runs a sample group with fictional people in
under a minute, assignments, anonymous question, gift ideas and
reveal card, so a judge or tester feels the full flow without
organising real people. Say demo end to remove it. Sample people
never count as real users. Say proof and the agent states its
stack honestly, including whether a Nebius key is connected.
Gift idea replies name the open model on Nebius Token Factory
only when that model actually answered, and SANTA_USAGE_LOG can
record provider and model per call with no personal data.
Organisers get invite text written for WhatsApp and work chat,
an upgrade command for the paid tier, and joining takes two
short messages when the wishlist comes second. The version story lives in VERSIONS.md.

## How the flow works in chat

Create a group.

    create Office Party budget 25 dollars date 2026-12-24

The agent replies with a join code and invite text to share anywhere.
Participants join:

    join ABC123 as Priya, wishlist books and coffee, dislikes candles

Organiser commands:

    status ABC123
    summary ABC123
    exclude ABC123 Priya not Rohan
    close ABC123
    nudge ABC123
    reopen ABC123
    remove ABC123 Priya
    reveal ABC123

Everyone asks privately:

    who ABC123
    ask ABC123 do you already own a french press?
    answer ABC123 not yet, I would love one
    bought ABC123
    sent ABC123
    inbox ABC123
    thanks ABC123 I loved it
    leave ABC123
    my groups

The ask and answer relay is anonymous both ways. A Santa can check
sizes, colours and duplicates without giving the game away. Wishlist
links are shown only to the giver. Gift status shows the organiser
counts only, never who. Thank you notes open after the reveal.
Commands forgive natural phrasing and common date formats, and the
code can be left out when you are in exactly one group.

The agent tells each Santa only their own assignment, with gift ideas
and shopping search phrases. It never invents product links or prices.
Reveal opens after the exchange date. The organiser can add the word
force for a demo, and should not use it with a real group.

Free up to 8 participants. Beyond that the agent explains the paid
tier and shows the payment link from SANTA_PAYMENT_LINK. After paying,
the organiser says paid ABC123 to unlock the group. Real payment
processing is not built yet, this is the placeholder shape.

## Run the tests

Offline, no keys needed:

    python3 -m unittest discover -s tests

## Run the agent

    pip install -r requirements.txt
    cp .env.example .env

Fill in .env. AGENT_SEED is a long random phrase of your own. It is the
agent identity, so keep it private and never commit it. Load the file
into your shell, then:

    set -a
    source .env
    set +a
    python3 agent.py

The agent prints an inspector link and its address on startup.

## Environment variables

- AGENT_SEED. Required. Long random seed phrase, private.
- AGENT_NAME. Default secret-santa-agent.
- AGENT_PORT. Default 8002.
- SANTA_PROVIDER. nebius by default, openai as the alternative, none
  turns the model off. Gift suggestions fall back to rule based ideas
  whenever no key is set or a call fails.
- NEBIUS_API_KEY, NEBIUS_MODEL, NEBIUS_BASE_URL. Nebius Token Factory.
  Default base URL https://api.tokenfactory.nebius.com/v1. Confirm the
  model ID against the live Token Factory catalog when the key exists.
- OPENAI_API_KEY, OPENAI_MODEL, OPENAI_BASE_URL. OpenAI alternative.
- SANTA_STORE. Path for the local JSON store. Default
  .secret-santa-store.json in the working directory.
- SANTA_PAYMENT_LINK. Paid tier payment link shown to organisers of
  groups bigger than 8. Placeholder until real payments exist.
- SANTA_USAGE_LOG. Optional path for a model usage log holding
  provider, model and answered flag only. No personal data.

No keys live in this repo. Only environment variable names.

## Register on Agentverse

1. Create or sign in to your Agentverse account with the registration
   email.
2. Run the agent locally with the steps above.
3. Open the inspector link the agent prints and connect the mailbox,
   so the agent stays reachable through Agentverse while your machine
   is the host. For the build week, decide early whether the agent
   runs on your Mac or as a hosted Agentverse agent, and keep it up.
4. Fill in the public agent details. Write them like search text,
   because ASI:One ranking reads them. Name: Elfie the Secret Santa Agent.
   Description: hire me to run your Secret Santa group end to end.
   I create the group, collect wishlists, assign Santas in secret,
   suggest gifts within budget, nudge late joiners, and reveal
   everyone after the exchange. Keywords: secret santa, elfie, gift
   exchange, christmas, group gifts, wishlist, party organiser.
   Example prompts: create Office Party budget 25 dollars date
   2026-12-24. Join ABC123 as Priya, wishlist books and coffee.
5. Check the protocol list shows AgentChatProtocol 0.3.0 and the
   registration evaluation passes.
6. Test the full flow inside ASI:One. Create a group, join with a
   second account or a friend, close, ask who, and confirm the reply
   stays private.
7. Swap the real agent link into landing/index.html where it says
   AGENT_LINK_PLACEHOLDER, then host the landing page as the public
   live link for the submission.

## What is proven and what is not

Proven by the offline test suite, 74 tests: demo flow, group creation, joining, wishlist
capture, assignment correctness with exclusions and no mutual pairs,
secrecy of group views, anonymous relay, gift status counts, gift
suggestion fallback, paid tier gate, reveal card, store recovery from
corruption, gentle parsing, an eight person end to end simulation
with mistakes, and the copy rules.

Not proven until the first live run: mailbox connection, Agentverse
registration, ASI:One discovery, and the Nebius model call with a real
key. The agent shell follows the same uAgents pattern as PageProof,
which followed the current Fetch.ai examples.
