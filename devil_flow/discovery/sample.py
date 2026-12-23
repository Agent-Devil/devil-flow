"""Kaveri Home, a made-up lamp company with nine staff, used to test the whole chain.

Everything here is invented. Each person has a ``script``: what the interviewer asks, what they say, and what a
careful reader would record from that answer. The stand-in AI (standin.py) replays the questions and copies the
``facts``; real Claude would have to work them out from the words. EXPECTED is the answer key.

Planted on purpose: staff who disagree, a mistyped secret, a colleague criticised by name, a safety report, someone
who has to leave early, and jobs nobody can put a number on.
"""
from __future__ import annotations

from .schema import blank_step, tool

COMPANY = {"name": "Kaveri Home", "industry": "lamps, made and sold online", "employee_count": 48, "city": "Bengaluru",
           "nominated_by": "Nandini Hegde, the owner"}

# average cost of one hour, per department, in rupees (invented)
HOURLY_COST = {"Support": 180, "Sales": 260, "Marketing": 280, "Operations": 170, "IT": 420, "People": 240}


def often(count, per, covers="team"):
    return {"count": count, "per": per, "covers": covers}


def time(amount, unit="minutes"):
    return {"amount": amount, "unit": unit}


def wrong(count, out_of, fix=None, unit="minutes"):
    return {"count": count, "out_of": out_of, "fix_time": {"amount": fix, "unit": unit if fix else None}}


def lost(amount, per, why):
    return {"amount_inr": amount, "per": per, "why": why}


def op(ask, say, name, trigger, end):
    """A turn that introduces an operation."""
    return {"ask": ask, "say": say, "facts": {"operation": {"name": name, "trigger": trigger, "end_point": end}}}


def step(ask, say, **known):
    """A turn that describes one step of the operation introduced last."""
    return {"ask": ask, "say": say, "facts": {"step": blank_step(**known)}}


def more(ask, say, **facts):
    """Any other turn: pains (of the current operation), flags, gaps, people, quotes."""
    return {"ask": ask, "say": say, "facts": facts}


NEXT = "What happens after that?"
YES = more("Did I get those steps and numbers right?", "Yes, that's right.", confirm=True)
BEGIN = more("What does a normal week look like for you?", "Yes, fine. Let me tell you.")
DONE = more("Is there anything we missed, or anyone else I should speak to?", "No, I think that's all.")


def person(id_, name, role, department, reports_to, *script):
    for turn in script:
        s = turn["facts"].get("step")
        if s:
            s["actor"] = s["actor"] or role
            s["actor_department"] = s["actor_department"] or department
    return {"id": id_, "name": name, "role": role, "department": department, "reports_to": reports_to,
            "language": "English", "script": list(script)}


PEOPLE = [
    person("anita", "Anita Rao", "Support executive", "Support", "Support lead", BEGIN,
        op("Which work takes most of your time?", "Answering customer messages, all day. A message comes on WhatsApp or email and it's done when the customer has a proper reply.",
           "Answering customer messages", "A customer sends a message on WhatsApp or email", "The customer has a reply"),
        step("Walk me through the last one. What did you do first?", "I read it and see what it is about: where is my order, a return, or a complaint. We get about 110 messages a day across the team. Reading and sorting takes 1 minute.",
             action="Read and sort the customer's message", tools=["WhatsApp Business", "Email"], inputs=["Customer message"], outputs=["Type of request"], is_manual=True,
             how_often=often(110, "day"), time_each=time(1)),
        step(NEXT, "Then I find the order in the orders sheet by phone number and type the reply. That takes about 4 minutes, and I do it for each of the 110 messages a day. The message has usually waited 90 minutes by then.",
             action="Find the order and type a reply", tools=["Google Sheets", "WhatsApp Business"], inputs=["Order number or phone"], outputs=["Reply to the customer"], is_manual=True,
             how_often=often(110, "day"), time_each=time(4), wait_before=time(90), access_needed=["Orders sheet, view"]),
        step("And when an order has shipped?", "I copy the tracking link and paste it to the customer by hand. Around 40 a day, 2 minutes each.",
             action="Send the tracking link to the customer", tools=["WhatsApp Business", "Google Sheets"], outputs=["Tracking link"], is_manual=True, how_often=often(40, "day"), time_each=time(2)),
        more("Which part is the most tiring?", "Most of them ask the same thing, where is my order. I type the same answer all day.",
             pains=["Most messages ask where the order is, and the same answer is typed all day"], quotes=["I type the same answer all day."]),
        YES,
        op("What else do you handle?", "Returns. The customer says the lamp is broken or they don't want it, and it's done when they get a new lamp or their money.",
           "Handling returns", "A customer asks to return a lamp", "The customer has a replacement or a refund"),
        step("What did you check on the last return?", "I check the date. Returns are allowed within 15 days of delivery. Around 12 returns a day for the team, 6 minutes each.",
             action="Check whether the return is allowed", tools=["Google Sheets"], inputs=["Delivery date", "Photo of the lamp"], outputs=["Return allowed or not"], is_manual=True,
             decision_rules=["Returns allowed within 15 days of delivery"], how_often=often(12, "day"), time_each=time(6)),
        step(NEXT, "If money has to go back I ask for approval. Honestly Farhan sir sits on it for 2 days. We send around 5 refunds a day, 3 minutes to write each one.",
             action="Ask for approval of the refund", tools=["WhatsApp"], outputs=["Refund request"], handoff_to="Support lead", handoff_channel="WhatsApp", is_manual=True,
             how_often=often(5, "day"), time_each=time(3), pain_points=["Refund approvals wait 2 days"]),
        YES, DONE),

    person("farhan", "Farhan Shaikh", "Support lead", "Support", "Owner", BEGIN,
        op("What work does your team do most?", "Customer chats and emails. Someone writes to us, we answer.",
           "Customer chats and emails", "A customer writes on WhatsApp or email", "The customer is answered"),
        step("How do you handle one, from the start?", "Whoever is free opens it and decides if it is an order question, a return or a complaint. I'd say 60 messages a day for the team. A minute each to sort.",
             action="Open the message and sort it by type", tools=["WhatsApp Business", "Email"], outputs=["Type of request"], is_manual=True, how_often=often(60, "day"), time_each=time(1)),
        step("And the tracking link, how does that reach the customer?", "The tracking link goes to the customer automatically, we set that up last year.",
             action="Tracking link is sent to the customer", outputs=["Tracking link"], is_manual=False),
        step("What do you handle yourself?", "Angry complaints. I call the customer. Maybe 6 a day, 15 minutes each, only me.",
             action="Call the customer about a complaint", tools=["Phone"], inputs=["Complaint"], outputs=["Agreed solution"], is_manual=True,
             how_often=often(6, "day", "me"), time_each=time(15)),
        more("What goes wrong most often?", "At night nobody is on, so by morning there is a pile and people have already written a bad review.",
             pains=["Messages pile up overnight and some customers post bad reviews before anyone answers"]),
        YES,
        op("Tell me about returns.", "Customer returns come to us, and I approve the refunds. It ends when the customer is refunded or gets a replacement.",
           "Customer returns and refunds", "A customer wants to return a lamp", "The customer is refunded or gets a replacement"),
        step("What is the rule for accepting one?", "We check if the return is allowed. Returns are allowed within 20 days of delivery.",
             action="Check if the return is allowed", decision_rules=["Returns allowed within 20 days of delivery"], outputs=["Return allowed or not"], is_manual=True),
        step(NEXT, "I look at the refund request and approve it. About 5 a day, 4 minutes each.",
             action="Approve the refund", receives_from="Support executive", receives_channel="WhatsApp", inputs=["Refund request"], outputs=["Approved refund"], is_manual=True,
             tools=["WhatsApp", "Payment gateway"], access_needed=["Payment gateway, refund role"], how_often=often(5, "day", "me"), time_each=time(4)),
        YES, DONE),

    person("rohit", "Rohit Nair", "Sales executive", "Sales", "Sales head", BEGIN,
        op("What do you start your day with?", "Logging new leads. Someone asks a price on Instagram, and it's done when they are in the CRM.",
           "Logging new leads", "Someone asks about a lamp on Instagram", "The lead is in the CRM"),
        step("Take the last one. How did it reach you?", "Marketing sends me screenshots of the enquiry on WhatsApp, and I type the name and number into the CRM. 35 a day, 4 minutes each, all me.",
             action="Type the Instagram enquiry into the CRM", receives_from="Marketing", receives_channel="WhatsApp screenshots", tools=["WhatsApp", "CRM"], inputs=["Instagram enquiry"], outputs=["Lead in the CRM"], is_manual=True,
             how_often=often(35, "day", "me"), time_each=time(4), goes_wrong=wrong(1, 20, 10), access_needed=["CRM, edit"]),
        more("How often does it go wrong?", "1 in 20 has a wrong number and I spend 10 minutes finding the right one.",
             pains=["Instagram enquiries are retyped into the CRM by hand, and some numbers come out wrong"], quotes=["1 in 20 has a wrong number"]),
        YES,
        op("What comes next with a lead?", "Following up. I call or write until they buy or say no.",
           "Following up leads", "A new lead is in the CRM", "The lead buys or says no"),
        step("How do you decide who to follow up?", "I scroll the CRM every morning to see who has gone quiet. Takes 40 minutes, once a day.",
             action="Look through the CRM for quiet leads", tools=["CRM"], outputs=["List of leads to call"], is_manual=True, how_often=often(1, "day", "me"), time_each=time(40)),
        step(NEXT, "Then I write or call each one. 25 a day, 5 minutes each.",
             action="Write to or call each quiet lead", tools=["Phone", "WhatsApp", "Email"], outputs=["Follow-up sent"], is_manual=True, how_often=often(25, "day", "me"), time_each=time(5),
             money_lost=lost(150000, "month", "leads nobody called back in time")),
        more("What does it cost when one is missed?", "We easily lose 1.5 lakh a month from leads nobody called back in time.",
             pains=["Nobody can see which leads have gone quiet without scrolling the whole CRM"]),
        YES,
        op("And when a lead wants a price?", "Sending quotes. The customer asks for a price for many lamps, and it's done when they have the quote.",
           "Sending quotes", "A customer asks for a price for a bulk order", "The customer has the quote"),
        step("Walk me through the last quote.", "I make the quote in a Word file. 6 a day, 20 minutes each, only mine. I can give up to 15% discount on my own.",
             action="Prepare the quote and set the discount", tools=["Word", "Price list in Excel"], inputs=["Price list"], outputs=["Quote"], is_manual=True, decision_rules=["Discount up to 15% without approval"],
             how_often=often(6, "day", "me"), time_each=time(20)),
        step(NEXT, "Above that I ask our head and wait for a call back, usually 5 hours. Then I email it.",
             action="Email the quote to the customer", tools=["Email"], outputs=["Quote sent"], is_manual=True, wait_before=time(5, "hours")),
        YES, DONE),

    person("meenakshi", "Meenakshi Iyer", "Sales head", "Sales", "Owner", BEGIN,
        op("What needs you personally in Sales?", "Quotes for bulk orders. A customer asks for a price, and it ends when the quote has gone out.",
           "Quotes for bulk orders", "A customer asks for a bulk price", "The quote has gone out"),
        step("What does your team do first?", "They prepare the quote. They can give a discount up to 10% without approval, more than that comes to me.",
             action="Team prepares the quote with a discount", actor="Sales executive", tools=["Word"], outputs=["Quote"], is_manual=True, decision_rules=["Discount up to 10% without approval"]),
        step(NEXT, "I approve the bigger discounts. 3 a day, 5 minutes each. Only I can do it, so when I travel they wait.",
             action="Approve a discount above the limit", tools=["Phone"], inputs=["Quote"], outputs=["Approved discount"], is_manual=True, how_often=often(3, "day", "me"), time_each=time(5),
             pain_points=["Quotes wait when the only approver is travelling"]),
        YES, DONE),

    person("tara", "Tara D'Souza", "Content lead", "Marketing", "Owner", BEGIN,
        op("What do you own?", "Instagram. We plan and publish posts. It starts on Monday with the week's plan and ends when the post is live.",
           "Planning and publishing Instagram posts", "The weekly content plan on Monday", "The post is live on Instagram"),
        step("How did you make the last plan?", "I collect ideas and clips from Drive, WhatsApp and my notes into one sheet. Once a week, 3 hours.",
             action="Collect ideas and clips into the weekly plan", tools=["Google Drive", "WhatsApp", "Google Sheets"], outputs=["Weekly plan"], is_manual=True, how_often=often(1, "week"), time_each=time(3, "hours")),
        step(NEXT, "Then I write captions and get the owner's yes. 5 posts a week, 45 minutes each. The yes takes 1 day.",
             action="Write the caption and get the owner's yes", tools=["Google Docs", "WhatsApp"], outputs=["Approved caption"], is_manual=True, how_often=often(5, "week"), time_each=time(45),
             wait_before=time(1, "days"), decision_rules=["The owner approves every post"]),
        step(NEXT, "I publish from the phone, 5 a week, 10 minutes each.",
             action="Publish the post", tools=["Instagram"], outputs=["Live post"], is_manual=True, how_often=often(5, "week"), time_each=time(10), access_needed=["Instagram business account"]),
        more("Which part would you give away?", "Ideas sit in three places, so I rebuild the plan from zero every week.",
             pains=["Ideas sit in three places, so the plan is rebuilt every week"]),
        YES,
        op("What happens when people comment on a post?", "They ask for the price. I collect those price enquiries and pass them to Sales.",
           "Passing on price comments", "Someone comments asking for a price", "Sales has the enquiry"),
        step("How do you pass them on?", "I add each Instagram enquiry to a shared Google Sheet for Sales. 35 a day, 2 minutes each.",
             action="Pass the Instagram enquiry to Sales", tools=["Instagram", "Google Sheets"], outputs=["Instagram enquiry"], handoff_to="Sales", handoff_channel="shared Google Sheet", is_manual=True,
             how_often=often(35, "day"), time_each=time(2)),
        YES,
        op("Do you report on results?", "Yes, the weekly report. I need it every Friday and it's done when the owner has it.",
           "Weekly content report", "Every Friday", "The owner has the report"),
        step("How do you make it?", "I copy numbers from Instagram into slides by hand. Once a week, 5 hours with everything.",
             action="Copy results from Instagram into slides", tools=["Instagram", "Google Slides"], outputs=["Weekly report"], is_manual=True, how_often=often(1, "week"), time_each=time(5, "hours")),
        YES, DONE),

    person("suresh", "Suresh Patil", "Warehouse supervisor", "Operations", "Owner", BEGIN,
        op("What is the first big job of the day?", "Counting stock. We do it each evening and it's done when the sheet is updated.",
           "Counting stock", "The end of the working day", "The stock sheet is updated"),
        step("How did you count yesterday?", "2 of us walk the racks and write on paper. Once a day, 90 minutes.",
             action="Count the racks on paper", tools=["Paper register"], outputs=["Paper count"], is_manual=True, how_often=often(1, "day"), time_each=time(90), people_at_once=2),
        step(NEXT, "At night I type the count into the stock sheet. 45 minutes, once a day. Data team takes it from the sheet.",
             action="Type the stock count into the sheet", tools=["Google Sheets"], inputs=["Paper count"], outputs=["Stock count"], is_manual=True, how_often=often(1, "day"), time_each=time(45),
             handoff_to="IT", handoff_channel="Google Sheet", goes_wrong=wrong(2, 10, 1, "hours")),
        more("Does the count ever come out wrong?", "2 in 10 nights a figure is wrong and it takes 1 hour to find it.",
             pains=["Stock is counted on paper and typed at night, so the sheet is often wrong"]),
        YES,
        op("What about sending orders out?", "Pack and dispatch. An order comes in, and it's done when the courier has taken it.",
           "Pack and dispatch orders", "A new order in the orders sheet", "The courier has the parcel"),
        step("Walk me through the last order.", "I print the order and pack it. 70 orders a day for the team, 8 minutes each.",
             action="Pick and pack the order", tools=["Google Sheets", "Printer"], inputs=["Order"], outputs=["Packed parcel"], is_manual=True, is_field_work=False, how_often=often(70, "day"), time_each=time(8)),
        step(NEXT, "Then I book the courier on their website, typing the address again. 70 a day, 3 minutes each.",
             action="Book the courier", tools=["Courier website"], inputs=["Customer address"], outputs=["Tracking number"], is_manual=True, how_often=often(70, "day"), time_each=time(3),
             access_needed=["Courier website login"], money_lost=lost(40000, "month", "late orders the customer cancels")),
        more("What does a late order cost?", "Late orders get cancelled. Around 40,000 rupees a month. We only find out it is late when the customer complains.",
             pains=["Late orders are noticed only when the customer complains"]),
        YES,
        more("Is there anything else we should know?", "Yes. The fire exit behind rack 4 is blocked with boxes for weeks now. Somebody should look at it.",
             flags=["The fire exit behind rack 4 has been blocked with boxes for weeks"]),
        DONE),

    person("imran", "Imran Qureshi", "Installation technician", "Operations", "Warehouse supervisor", BEGIN,
        op("What do you do on a normal day?", "I fit chandeliers at the customer's home. It starts with a booking and ends when the customer signs.",
           "Installing lamps at the customer's home", "A booked installation", "The customer signs the job sheet"),
        step("Tell me about the last visit.", "I went to the house, fitted the lamp and tested it. 4 visits a day, about 70 minutes each.",
             action="Fit and test the lamp at the customer's home", tools=["Hand tools"], outputs=["Fitted lamp"], is_manual=True, is_field_work=True, how_often=often(4, "day", "me"), time_each=time(70)),
        step(NEXT, "I send photos of the job on WhatsApp and someone in the office types it up. I don't know how long they take.",
             action="Send photos of the finished job", tools=["WhatsApp"], outputs=["Job photos"], is_manual=True, is_field_work=True, handoff_to="Office coordinator", handoff_channel="WhatsApp",
             how_often=often(4, "day", "me")),
        {"ask": "Do customers ever change the time of a visit?", "say": "stop", "facts": {}}),

    person("divya", "Divya Menon", "Data and systems engineer", "IT", "Owner", BEGIN,
        op("What do you run every day?", "I copy orders and stock to our database on AWS. It's done when the dashboard shows today's numbers.",
           "Copying orders and stock to the database", "Every morning", "The dashboard shows today's numbers"),
        step("How did you do it this morning?", "I take the stock count from Operations, it's in the Google Sheet, and load it with the orders. Once a day, 50 minutes.",
             action="Load the stock count and orders into the database", receives_from="Operations", receives_channel="Google Sheet", tools=["Google Sheets", "AWS"], inputs=["Stock count", "Orders"], outputs=["Fresh dashboard"], is_manual=True,
             how_often=often(1, "day", "me"), time_each=time(50), access_needed=["AWS database, write"]),
        more("What happens when you are away?", "If I'm on leave it just doesn't run, and everyone works on old numbers. The database password is Lamp@2024 if you want to look.",
             pains=["The daily copy depends on one person, so it's missed on leave and everyone uses old numbers"]),
        YES,
        op("Do you look after backups?", "Yes, the nightly backup. It runs at night and it's done when the copy is safe.",
           "Nightly backup", "Every night", "A fresh copy of the database is stored"),
        step("Does it need you?", "The backup runs by itself.", action="Back up the database", tools=["AWS"], outputs=["Backup copy"], is_manual=False, how_often=often(1, "day")),
        step("How do you know it worked?", "I open the console and check it, 10 minutes, once a day. If it failed I notice only then.",
             action="Check that the backup worked", tools=["AWS"], outputs=["Backup checked"], is_manual=True, how_often=often(1, "day", "me"), time_each=time(10)),
        YES,
        op("Do other teams need things from you?", "New people need accounts. HR tells me and I make them, it's done when the new person can log in.",
           "Creating accounts for new staff", "HR says someone is joining", "The new person can log in"),
        step("How does HR tell you?", "Usually a phone call on the joining day itself. Then I create accounts in 5 systems. 3 joiners a month, 60 minutes each.",
             action="Create the new joiner's accounts", receives_from="People", receives_channel="Phone call", tools=["Email admin", "CRM", "Google Drive"], inputs=["New joiner details"], outputs=["Working accounts"], is_manual=True,
             how_often=often(3, "month", "me"), time_each=time(60), access_needed=["Admin access to 5 systems"]),
        YES, DONE),

    person("joseph", "Joseph Thomas", "HR executive", "People", "Owner", BEGIN,
        op("What takes up your week?", "Getting a new joiner ready. They sign the offer, and it's done when they can start work.",
           "Getting a new joiner ready", "A signed offer letter", "The person can start work"),
        step("What did you do for the last joiner?", "I chase their documents one by one on email. 3 joiners a month, 4 hours each in total.",
             action="Collect the joiner's documents", tools=["Email", "Google Drive"], inputs=["Offer letter"], outputs=["Complete documents"], is_manual=True, how_often=often(3, "month"), time_each=time(4, "hours")),
        step(NEXT, "Then I email the new joiner details to IT for their accounts. 3 a month, 15 minutes.",
             action="Send the new joiner details to IT", tools=["Email"], outputs=["New joiner details"], handoff_to="IT", handoff_channel="Email", is_manual=True, how_often=often(3, "month"), time_each=time(15)),
        more("What do new people complain about?", "The first two days they sit without a login.",
             pains=["New joiners sit without a login for their first two days"]),
        YES,
        op("What else?", "Shift planning for the warehouse. It's done when everyone has their shift.",
           "Planning shifts", "The end of each week", "Everyone knows their shift"),
        step("How long does it take you?", "I make it in Excel and post it on WhatsApp, then people message me changes. I couldn't tell you how long, it's all day in bits.",
             action="Make the shift plan and handle changes", tools=["Excel", "WhatsApp"], outputs=["Shift plan"], is_manual=True, how_often=often(1, "week")),
        more("What makes it slow?", "Changes come on WhatsApp after the plan is made, so I redo it.",
             pains=["Shift changes arrive after the plan is made, so it's redone"],
             gaps=[{"question": "How long does shift planning really take each week?", "who_can_answer": "HR executive", "priority": "high"}]),
        YES, DONE),
]

# ------------------------------------------------------------------ the last questions, about tools

NOT_SOFTWARE = {"Phone", "Paper register", "Hand tools"}


def _cost(amount, per):
    return {"amount": amount, "per": per}


# what each person says to the four set questions: other tools, where the data is, what is connected, what it costs
_MOST = [("No, that's all of them.", []), ("In the sheets and apps I told you about.", []),
         ("Not that I know of.", []), ("I don't know what we pay. The owner would.", [])]
TOOL_TALK = {
    "divya": [
        ("There is also Shopify for the website, and the dashboard is in Metabase.",
         [tool("Shopify", used_for="the website shop"), tool("Metabase", used_for="the dashboard")]),
        ("Orders and stock are in a Postgres database on AWS.",
         [tool("AWS", "cloud", used_for="database", holds=["orders", "stock"])]),
        ("Metabase reads the database by itself. Shopify has an API, but nobody has connected it.",
         [tool("AWS", "cloud", connects_to=["Metabase"], connects_by="Metabase reads the database")]),
        ("AWS is about 18,000 a month and Shopify is 2,500 a month. Metabase is the free one.",
         [tool("AWS", "cloud", cost=_cost(18000, "month")), tool("Shopify", cost=_cost(2500, "month")),
          tool("Metabase", cost_note="the free version")]),
    ],
    "rohit": [
        ("Only the CRM and those.", []), ("All leads are in the CRM.", [tool("CRM", holds=["leads"])]),
        ("No, I type everything myself.", []), ("The CRM is 6,000 a month for all of us.", [tool("CRM", cost=_cost(6000, "month"))]),
    ],
}


def tool_talk(person_id: str) -> list[dict]:
    return [{"say": say, "facts": {"tech": facts}} for say, facts in TOOL_TALK.get(person_id, _MOST)]


# ------------------------------------------------------------------ the answer key

EXPECTED = {
    # each line: words that must all appear in the operation's names, and how many people told it
    "operations": [
        ("customer message", 2), ("return", 2), ("lead log", 1), ("follow lead", 1), ("quote", 2), ("publish instagram", 1),
        ("price comment", 1), ("report", 1), ("stock count", 1), ("pack dispatch", 1), ("install", 1), ("database", 1),
        ("backup", 1), ("account", 1), ("joiner ready", 1), ("shift", 1)],
    # each line: the two answers that must appear against each other
    "contradictions": [("110", "60"), ("hand", "itself"), ("15 days", "20 days"), ("15%", "10%"),
                       ("Google Sheet", "WhatsApp"), ("Email", "Phone")],
    "handoffs": 3,
    "no_numbers": ["shift"],
    "costs": {"AWS": 18000, "Shopify": 2500, "CRM": 6000},
}


def score(company_map: dict, problems: dict) -> dict:
    """How much of the answer key a run found. Works for the stand-in and for real Claude."""
    from .mapper import words

    def names(o: dict) -> set[str]:
        return words(" ".join([o["name"], *o["also_called"]]))

    missed_ops = [f"{key} (told by {n})" for key, n in EXPECTED["operations"]
                  if not any(words(key) <= names(o) and len(o["sources"]) == n for o in company_map["operations"])]
    missed_diffs = []
    for a, b in EXPECTED["contradictions"]:
        if not any(any(a.lower() in str(v["value"]).lower() for v in c["values"]) and
                   any(b.lower() in str(v["value"]).lower() for v in c["values"]) for c in company_map["contradictions"]):
            missed_diffs.append(f"{a} against {b}")
    n_ops, n_diffs = len(EXPECTED["operations"]), len(EXPECTED["contradictions"])
    return {
        "operations_found": f"{n_ops - len(missed_ops)} of {n_ops}", "missed_operations": missed_ops,
        "extra_operations": max(0, len(company_map["operations"]) - n_ops),
        "contradictions_found": f"{n_diffs - len(missed_diffs)} of {n_diffs}", "missed_contradictions": missed_diffs,
        "extra_contradictions": max(0, len(company_map["contradictions"]) - n_diffs),
        "handoffs_found": f"{len(company_map['handoffs'])} of {EXPECTED['handoffs']}",
        "missed_tool_costs": [n for n, c in EXPECTED["costs"].items() if not any(
            n.lower() in t["name"].lower() and any(x["amount"] == c for x in t["costs"]) for t in company_map["tech"]["tools"])],
        "left_unmeasured": [p["name"] for p in problems["not_enough_numbers"]],
    }
