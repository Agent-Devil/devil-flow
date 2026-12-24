---
description: Connecting a company's apps: which common business apps can be reached, in what way, and what to check first. Read it for a job that takes data from, or writes to, an app that is not connected yet.
---
What is known about connecting apps. Prices, limits and what an app offers change often. Treat this as where to look first,
and have a person check the app's own pages before anything is promised.

## Which way to connect, best first
1. The app's own API or its own MCP connector, with the client's own login and the fewest permissions that do the job.
2. Messages the app sends by itself when something happens (webhooks).
3. A regular export or a shared file.
4. Reading a database with a login that cannot write.
5. A channel the staff already use, such as email or a sheet.
6. Working the app's screens. It breaks when the screen changes, so it comes last.
Say why a better way was not possible.

## Ask about each app
- Which plan the client pays for. Many apps open their API only on higher plans.
- Who is the administrator, and whether they agree to give access.
- How many calls a day the plan allows, against how many the job makes in the busiest hour.
- Whether there is a test account, so that nothing real changes while it is being built.
- Whether the same thing sent twice makes two entries, and how to ask the app if the first one arrived.

## Common apps
| App | What was found |
| --- | --- |
| Google Sheets, Drive, Calendar, Gmail | own API, and connectors are common |
| Zoho CRM, Books, Inventory, Desk | own API, and an MCP service from Zoho |
| Shopify, WooCommerce | own API and webhooks |
| Razorpay | own API and webhooks; reading payments is separate from moving money |
| WhatsApp Business | official API only, directly or through a provider such as Wati; messages cost money and need approved templates |
| Slack, Notion, HubSpot, QuickBooks, Xero | own API, and connectors are common |
| TallyPrime | no online API; a small program must run beside an open Tally on the office computer |
| Busy, IndiaMART, Shiprocket, Delhivery, Keka | no ready connector was seen in the lists we checked; ask the vendor about an API or an export |

## Services that connect many apps at once
Zapier, Composio and similar services reach hundreds of apps through one account. They save building time. In return the
client's data and logins pass through another company, there is a price per use, and everything stops when that service
does. Use one only after the client has agreed to that company by name.
