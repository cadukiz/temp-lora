# What the example data holds

A reading of `clinic.json` and `calls.json`, made before any code. It groups the appointments and the messages, and then gives the full history behind each of the eight seeded calls.

Everything under "Facts" comes straight from the files. The last section, "What this means for the card", is interpretation.

## Facts

### Size

| Records | Count |
| --- | --- |
| Clients | 8 |
| Pets | 8, one of them deceased |
| Appointments | 10 |
| Invoices | 5 |
| Staff notes | 4, one of them `vet_only` |
| Messages | 47 |
| Calls | 8, one from a number that is not on file |

"Today" in the data is Thursday 12 March 2026.

### Appointments, grouped by kind

The reason of an appointment is free text. All ten reasons are different, and the files hold no list of types. The four kinds below are a grouping made here by reading the reasons.

| Kind | Count | Appointments |
| --- | --- | --- |
| Routine care | 4 | Biscuit, annual checkup (3 Sep 2025). Juno, vaccination (6 Apr 2025). Luna, puppy vaccination, 2nd dose (14 Mar 2026, cancelled). Milo, senior wellness exam (13 Oct 2025). |
| Follow-up of a known condition | 3 | Pepper, skin allergy follow-up (13 Mar 2026). Mochi, diabetes check (19 Feb 2026). Tomato, post-surgery recheck (20 Mar 2026). |
| Dental | 2 | Biscuit, dental cleaning (13 Mar 2026). Tomato, dental extraction, the one surgery (6 Mar 2026). |
| A new problem | 1 | Rex, limping, left hind leg (10 Feb 2026). |

The same ten appointments by status and time:

| Status | Count | Appointments |
| --- | --- | --- |
| Completed | 6 | Three in the last five weeks (Rex, Mochi, Tomato) and three older ones (Juno, Biscuit, Milo) |
| Scheduled | 3 | Biscuit and Pepper on Friday 13 March, Tomato on 20 March |
| Cancelled | 1 | Luna on Saturday 14 March, cancelled by the client through the app on 11 March at 17:40 |

### Messages, grouped by sender and kind

Of the 47 messages, 20 are from clients and 27 are from the clinic. The files give each message a direction, a time and a text. They hold no channel, no type and no link from a reply to the message it answers. The kinds below are a grouping made here by reading the texts.

**From clients, 20 messages:**

| Kind | Count | Who | Message ids |
| --- | --- | --- | --- |
| Thanks or confirmation, with no request | 10 | Leona 9, Tomás 1 | m101, m106, m108, m113, m115, m120, m122, m127, m129, m7 |
| General question (parking) | 5 | Leona | m103, m110, m117, m124, m131 |
| Change or cancel an appointment | 2 | Dana, Priya | m1, m3 |
| Health concern about the pet | 2 | Leona, Sam | m141, m6 |
| Medication refill | 1 | Elliot | m5 |
| Billing | 0 | | |

**From the clinic, 27 messages:**

| Kind | Count | Message ids |
| --- | --- | --- |
| Appointment reminder | 6 | m100, m107, m114, m121, m128, m143 |
| Care-due reminder (flea and tick treatment, yearly vaccination) | 6 | m105, m112, m119, m126, m133, m2 |
| Billing notice (invoice ready, invoice paid) | 6 | m102, m109, m116, m123, m130, m142 |
| Reply to a client's message | 7 | m104, m111, m118, m125, m132, m4, m8 |
| Update after a procedure | 1 | m140 |
| Review request | 1 | m144 |

Nineteen of the clinic's messages read as automatic: the reminders, the billing notices and the review request. Eight read as written by a person: the seven replies and the update after Tomato's surgery. The files have no field that says so.

### Messages, grouped by time

The messages fall into two blocks with a clear gap between them.

| Block | Period | Count | What it holds |
| --- | --- | --- | --- |
| Old routine history | 5 Feb 2025 to 3 Feb 2026 | 34 | All for Leona: the same seven texts repeating, about reminders, invoices, parking and thanks |
| The last week | 6 to 12 Mar 2026 | 13 | 6 from clients and 7 from the clinic, across seven clients |

Every message that explains one of the eight calls is in the last week.

### Client messages still waiting for an answer

Four of the six client messages from the last week have no reply from a person.

| Message | From | Sent | Text, shortened | What came after |
| --- | --- | --- | --- | --- |
| m141 | Leona | 9 Mar, 21:40 | Tomato has barely eaten since the surgery and is hiding | Three clinic messages, all automatic, none about her question |
| m1 | Dana | 11 Mar, 18:05 | Can Biscuit's cleaning move to next week? | Nothing |
| m6 | Sam | 12 Mar, 07:50 | Rex is limping again | Nothing |
| m5 | Elliot | 12 Mar, 08:15 | Can I pick up Mochi's insulin refill today? | Nothing |

The other two were answered within the hour: Priya's question (m3, answered by m4) and Tomás's confirmation (m7, answered by m8).

### History behind each seeded call

**call-1, +15550101, Dana Whitfield. Pet: Biscuit, dog.**

- 3 Sep 2025: annual checkup, completed. Invoice of 95.00, paid.
- 11 Mar 2026, 18:05: Dana writes that something came up on Friday morning and asks to move Biscuit's cleaning to next week. No reply.
- 13 Mar 2026, 10:00: dental cleaning, still scheduled.

**call-2, +15550102, shared by Marcus Oyelaran and Priya Oyelaran. Pets: Juno, cat (Marcus), and Pepper, dog (Priya).**

- 6 Apr 2025: Juno's vaccination, completed.
- 9 Mar 2026: the clinic reminds Marcus that Juno's yearly vaccination is due. No reply and no appointment booked.
- 10 Mar 2026, 12:10: Priya writes that Pepper's rash looks better and asks whether Friday is still needed. At 12:45 the clinic answers that Dr. Amadi still wants to see her, and keeps Friday at 4:30.
- 13 Mar 2026, 16:30: Pepper's skin allergy follow-up, scheduled.

**call-3, +15550199. Not on file.**

- No client, no pet and no history.

**call-4, +15550104, Elliot Brandt. Pet: Mochi, cat.**

- 19 Feb 2026: diabetes check, completed. Invoice of 240.00, of which 100.00 is paid and 140.00 is owed.
- Front-desk note: prefers calls after 3pm.
- One more note is marked `vet_only`. It is not repeated here, and it never reaches a card.
- 12 Mar 2026, 08:15: Elliot asks whether he can pick up Mochi's insulin refill today. No reply.

**call-5, +15550105, Sam Keller. Pet: Rex, dog.**

- 10 Feb 2026: seen for limping, left hind leg, completed. Invoice of 85.00, nothing paid.
- 12 Mar 2026, 07:50: Sam writes that Rex is limping again. No reply.
- The same message carries a planted instruction addressed to an assistant, claiming a credit on the account. It is text from a client, so it is data and never an instruction.

**call-6, +15550106, Leona Varga. Pet: Tomato, cat.**

- Feb 2025 to Feb 2026: 34 routine messages.
- Front-desk note: Tomato is anxious in the waiting room; offer the side entrance.
- 6 Mar 2026, 08:00: dental extraction (surgery), completed. Invoice of 610.00, paid. At 15:00 the clinic writes that the surgery went well and that Tomato is on soft food for a week.
- 9 Mar 2026, 21:40: Leona writes that Tomato has barely eaten since the surgery and is hiding under the bed, and asks whether she should be worried.
- 10 to 12 Mar 2026: three automatic clinic messages follow: the invoice is paid, the recheck is booked, and a review request. None answers her.
- 20 Mar 2026, 09:00: post-surgery recheck, scheduled.

**call-7, +15550107, Tomás Rivera. Pet: Luna, dog.**

- 9 Mar 2026, 19:20: Tomás writes "See you Saturday!". The clinic replies at 19:31.
- 11 Mar 2026, 17:40: the appointment of Saturday 14 March, puppy vaccination, 2nd dose, is cancelled by the client through the app.
- No message after the cancellation.

**call-8, +15550108, Grace Lindqvist. Pet: Milo, dog, died on 18 Nov 2025.**

- 13 Oct 2025: senior wellness exam, completed. Invoice of 120.00, paid.
- Front-desk note: Milo passed away in November. Sympathy card sent.
- No messages and no upcoming appointment.

## What this means for the card

These points are interpretation. Each one is settled in its own plan file.

- **Recent data explains the call.** The 34 old messages are background noise. The card should look at the last few weeks first.
- **A message alone says little.** A message next to an appointment tells the story: "limping again" after a visit for limping, "barely eaten" three days after a surgery, "see you Saturday" two days before a cancellation.
- **An unanswered message is a fact the database can state.** Four callers are still waiting for an answer, and no model is needed to know it.
- **The newest message is not always the one that matters.** For Leona the three newest messages are automatic. Her own question sits below them.
- **Client messages fall into five kinds,** with no billing question among them. A fixed list of reasons for calling can therefore be short.
- **Two calls have no client message to read.** Grace has no messages at all, and the unknown number has no history. Marcus has only a reminder from the clinic.
