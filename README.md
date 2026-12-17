# Project Management Muhick

An ERPNext 16 add-on for an engineering contractor that runs its business project by project:
budgets and commitments, procurement with approvals, site stores, labour, subcontracts, claims
and certificates, retention, payments and the controls around them.

## What it adds

**Projects**

- Sales-to-project handover with a mandatory handover pack the Project Manager accepts or returns.
- The bid's BOQ is the opportunity's item table, each line with its stage (milestone): an item, or the
  client's own wording with its unit, which needs no item in the item list. The bid price is its total. While the bid is prepared it follows the estimate on saving: a line per
  stage, item, unit and currency of every tab (freight, labour and overheads too), the quantities of its
  estimate lines added up and an imported good's insurance, duty and levy in its cost. A new line starts
  at its cost until Set Bid Price prices the BOQ; a priced line keeps its price, a line typed on the BOQ
  stays, and one the estimate no longer has goes. Estimate lines with no item yet, and lines priced as a
  share of the contract value, stay out. Each line keeps the currency it is quoted in: its rate and amount in it,
  and in the bid's at the exchange rate, the bid's one rate for that currency (changed on the BOQ or the
  estimate, it changes on both). Each line shows its cost price, bid price and gross profit in the bid's
  currency: the cost price is the line's own cost in the estimate (as Set Bid Price shares the price
  out), or the one typed or uploaded on a line the estimate does not cost. Under the BOQ: its totals by
  system in each currency and in the bid's with their cost and gross profit, the exchange rates, the
  import taxes in its prices, and the bid price without VAT, the gross margin, the VAT and the bid
  price with it. The stage goes with the lines to the quotation and the sales order;
  the project's BOQ is created from the sales order's lines.
- The BOQ to and from Excel: Download under the BOQ table gives its saved lines with their cost price,
  bid price and gross profit, the amounts as formulas. Upload (.xlsx, .xls or .csv) takes that workbook
  back, or the client's own bill of quantities (Item, Description, Unit, Qty, Rate, Amount, with its
  headings and notes); hidden sheets are not read. Each line goes on the BOQ line it is (by its No. and
  item, else its item, stage and unit, else its wording) or is added; a line from the estimate takes
  only its bid price. A line naming no item keeps its wording; its unit is matched to the unit list
  (LM as Meter, a lump sum ITEM as Unit). The quotation takes such lines in their own unit, requests
  for quotation and supplier quotations leave them out, and a sales order needs an item on each line.
- Bill of Quantities as a list of items from the Item master (stock or non-stock), each with its
  milestone and the quantities requested, purchased and consumed so far in the item's stock unit,
  kept current as requests, orders and issues are submitted. Variation order lines are items too.
- A bid's cost estimate on the opportunity, laid out sheet by sheet as the business's budget
  workbook, each sheet a tab: Equipment (tools and equipment together), Installation Materials, Taxes
  and Freight, Labour, Preliminaries and Administrative, Budget Summary and Profitability (the tabs
  named as the workbook's sheets: Taxes, Administrative). Each table has the
  columns of its sheet (system, description, brand, unit, people, qty, rate, amount as quoted,
  amount without VAT, supplier) and its sub totals by system under it, each currency in its own (with
  another currency, also totalled in the company's). Every line's item or service
  (equipment, materials, labour, transport, commissions...) is picked from the item master (a Labour
  line's from the items that keep no stock) and brings its name, unit, brand, default cost code and
  price (the bid's lowest supplier quotation, else the
  last purchase price). A cost code is optional on the estimate and suggested from the item, the
  description or the tab; on the project budget every line needs one. Its lines are those
  of the project budget: a stage from the shared milestone list (the system or phase it is for), its
  supplier, brand and cost code, its amount as quoted in its currency and its amount
  in the company's currency without VAT (people x qty x rate at the line's exchange rate, a rate
  quoted with VAT taken without it, or a share of the contract value).
- The Taxes tab follows the estimate. Import Taxes, as the Taxes sheet: a row for each imported good of Equipment and
  Installation Materials (marked International, or priced in another currency unless marked Local), kept to its line
  on every save, with each good's total, insurance,
  customs value (C.I), import duty (ID), VAT, infrastructure levy (IL) and total tax, at its own
  rates (goods from the East African Community pay VAT only), with the freight and clearing lines,
  the total with freight (CFR) and what the imports cost the budget (insurance, duty, levy and
  freight; the VAT is claimed back). A good starts at the usual rates in Muhick Settings, or at those
  of the Item Tax Template on its item or item group, the one valid that day: a template line gives
  its own rate or marks the tax Not Applicable, and the settings name the account of each tax. A rate
  can still be changed on the row, with the origin and the shipment, and stays; Apply Current Rates puts today's on
  an open bid. A row typed by hand stays; the table shows Stage and the sheet's columns in its order, the item
  code on the row. Local Taxes: every line of Equipment, Installation Materials,
  Preliminaries and Administrative but the imported goods (and a Labour or freight line quoted with VAT), read
  only. A price quoted with VAT has it worked out (18 of every 118 at 18%); a price without VAT, or a share of
  the contract value, has it added at its item's rate (none when its Item Tax Template marks VAT Not Applicable),
  else the usual rate. The tab ends with the import taxes and the local VAT in each currency (another currency
  also in the company's), and a summary in the company's currency: duty, levy, import VAT, local
  VAT, the total taxes of both, the VAT claimed back and what the imports cost. A line quoted with VAT keeps the VAT
  rate it was worked out at, so a later change of the rate leaves old bids as they are.
- Pricing the bid: Set Bid Price (under Cost Estimate) takes a target margin and works out the price as
  the cost divided by one less the margin, counting lines priced as a share of the contract value. It
  sets the BOQ's rates without VAT so the BOQ comes to that price, each line by its own cost in the
  estimate, the costs on no BOQ line and the margin spread in proportion; a line with no cost keeps
  its rate. With no BOQ it sets the Bid Price. Rates can still be changed by hand.
- The quotation goes out from the opportunity (Create > Quotation), once the BOQ has its bid prices: the
  client's copy prints as Muhick Quotation, its lines under their stages with VAT, the terms and the
  signatures, and Email to Client sends it with the print attached. The lead form no longer offers its
  own quotation, so every quote carries its bid's costs and margin.
- The Budget Summary tab (equipment and materials system by system with their suppliers, the origin,
  shipment and taxes of the imported ones, then taxes and freight, installation costs and overheads,
  the grand total, contract value, project cost and profit; each amount, tax and amount without VAT in
  its own currency, a USD line's in USD and a UGX line's in UGX, and with lines in another currency each
  row also totalled in the company's currency; under it the grand total, contract value and project
  cost the same way, the margin in the company's currency) and the Profitability tab (the contract
  value less each part without VAT, the margin and its percentage). The actions are under Cost
  Estimate at the top: lines from the BOQ, prices from the bid's supplier quotations, and Excel.
- Estimates and budgets prepared in Excel: Download Excel gives a sheet per section and the Tax
  Computation sheet, with the amounts worked out and lists to pick stages, cost codes, currencies,
  procurement types, countries and shipment from. Upload from Excel (.xlsx, .xls or .csv) also reads
  the business's own budget workbooks: each line into its tab by the sheet or the heading above it,
  the stage from the system headings (a misspelt one still finds its milestone, a new one is added to
  the list) or from a phase's sheet, the number of people from a labour sheet's No column, the
  currency from columns such as "Amount (USD)", rows copied in another sheet's layout checked
  against their own amount, each line linked to the item its description names, and the Taxes sheet
  good by good with its rates. Every row is checked
  first: with any mistake nothing changes and each one is listed by sheet and row.
- A project budget laid out like the bid's estimate, tab for tab: Equipment, Installation Materials,
  Taxes (Import Taxes, Freight and Clearing and Local Taxes, following the lines), Labour and Administrative (tools
  with the equipment),
  each with its sub totals, then Budget Summary (with each section against the stages), Profitability
  and Budget Position (the cost codes and totals). A budget starts from all its bid has: the estimate's
  lines tab by tab and its tax computation (or, with no estimate, the BOQ's items at what they cost), the
  contract value and the project's BOQ. When the project is handed over this becomes its draft budget,
  assigned to the Project Manager to adjust before approval, and a budget started by hand fills itself
  as soon as its project is picked. Under Budget Lines at the top, lines can also be uploaded from Excel,
  taken from the activity plan's items or the bid again, and typed in on their tab. Every line has a
  cost code. What the tax computation
  costs (its insurance, duty and levy) counts under the import cost code, stage by stage. A line takes
  the project's milestone of its stage once the activity plan creates it. The budget also has the
  Budget Summary print (sections against the stages and their months, contract value, margin, cost
  codes and signatures) and a cash plan by month. A purchase request is checked against its milestone's
  budgeted quantities, and one for items the budget places only in another milestone needs a
  justification. A budget's stages need not be named as the schedule's milestones: a stage named as one joins it
  by itself, and any other is linked with Budget Lines > Link Stages to Milestones, even on an approved budget,
  which changes no figure. Until then its lines count for every milestone, and the budget and the plan name it. Quantity counts like money: an item past its budgeted quantity is over budget however
  much its cost code has left, on the request, the procurement requisition, an order or an invoice with
  no request or order behind it. What an approved request covers is not asked again. Quantities are
  compared in the item's stock unit, and a budget revision can change one (also in the stock unit)
  without touching the budget's own lines.
- Commitments: approved purchase orders, subcontracts, requisitions and labour reduce the available
  budget at once, before anything is paid. Original Budget, Approved Variations, Current Budget and
  Forecast Final Cost are kept separately; an approved budget is changed only by a revision.
- Activity plan laid out as the business's activity schedule, in one outline: ID, task name, type,
  duration in working days (Monday to Friday), start, finish and predecessors written as scheduling
  tools write them (25,28 or 6SS or 25FS+2 days), with a bar for each row. Dates work themselves out from
  the durations and predecessors, and IDs and links follow when a row is moved or added; a start is typed
  only where neither a row nor a group above it has predecessors. A row is a subtask of the row whose ID
  it names as its Group Task ID, a row with subtasks is a group task, and Type on each row says which it
  is. The top rows are the milestones, past a row that only wraps them such as the project's name. All
  are standard ERPNext Tasks in the same tree, loaded from the budget or a Project Template, uploaded from
  Excel (also a scheduling tool's export; Schedule > Download Template gives an empty sheet, with an example
  and how to fill it in) or entered on the plan. Schedule > Get Milestones takes a milestone for each stage
  of the project's budget, in the budget's order, keeping a milestone task the project already has with what is
  under it, and fills Local Procurement and Import Procurement with the goods each stage buys (one row per
  item, in its stock unit; what comes from stock is left out). Pick a Project Template there to load it
  instead; a project whose budget names no stage takes its own tasks, else its BOQ's stages. Each save of a
  draft plan takes from the budget what it gives the plan's milestones: of an item, what the two tabs do
  not list yet under the milestone is added (so moving rows under activities keeps them), and each
  subcontracted work (a line under a cost code of the Subcontract category) gets a Subcontractors row from
  the milestone's start, named by its description, with the supplier the line names as the proposed
  subcontractor, unless an activity of that name in the milestone is subcontracted. Each milestone is a card, with + Add Subtask under
  each group; milestones and group tasks fold, and each subtask has a responsibility to filter by. Once
  approved, each milestone shows its tasks
  done and where it stands, on the plan and on the project, with the client's sign-off requested by email
  and its date recorded. The Milestones tab holds weights, valuations and claims. The first approved dates
  stay as a baseline, and revisions state why the schedule moved.
- The activity plan holds the procurement plan on three tabs. Local Procurement and Import Procurement list
  the items each activity needs (or a milestone alone), as bought: each is needed on site when its activity
  starts unless a date is typed, and is to be ordered its lead time before (the item's Lead Time in days to
  start with; once the days to manufacture, to ship from the supplier to the port and to bring from the port to
  site are given, their sum, the two shipping legs on imports only). Each row names its supplier, brand and
  country of origin: the supplier and brand the budget line gives (else the item's brand), the country from the
  supplier. Both tabs show these columns in the procurement schedule's order, the two shipping legs on Import
  Procurement only, and plans made before them took their suppliers, brands and countries the same way when the site
  was updated. Subcontractors has a row for each activity the schedule gives a subcontractor, with the
  proposed subcontractor, the lead time to bring them in and the engage-by date. The schedule shows each
  activity's items and subcontractor under its name. The budget and the milestone material requests take
  the items from both tabs. Reports Local Procurement Plan, Import Procurement Plan (with the consignment
  carrying each item) and Subcontractor Plan (with its request for quotation and agreement) read the current
  approved plan of each project, or the one awaiting approval, and flag what is late or due soon. The
  Procurement Schedule print lays the plan out landscape, in the house colours: the imports, then the local
  purchases, then the subcontracted activities, numbered on, each with its supplier, brand, country of origin,
  lead time, expected date of order, the days to manufacture, to the port and to site, and the expected date of
  receipt on site.
- Requests drafted from the approved activity plan, each day, for the Procurement Manager: a draft material
  request per milestone for the items bought locally, 14 days before their order-by date, and one for the
  imported items 30 days before; a draft subcontract RFQ for each subcontracted activity 30 days before its
  engage-by date, with the proposed subcontractor, for the Project Manager to complete and issue. The
  Procurement Manager is notified of each, and the Project Manager of each RFQ. The days, and a switch, are in
  Muhick Settings > Procurement and Payments > Requests from the Activity Plan; the reports' "due soon" follows
  them. Each line is drafted once (its Request Drafted or RFQ Drafted date shows when), less what requests for
  its milestone already ask for; one an RFQ or agreement covers, or needed on site before today, is left.
- Cash requisitions with accountability, weekly labour schedules and casual sheets, paid from the weekly payment
  plan. Cash goes on the person's account until they account for it; see Finance and controls.
- Subcontract RFQ and evaluation, emailed or printed for the subcontractors with no budget or other bidders on it;
  agreement; a requisition for its advance, signed off by Finance and the General Manager and paid from the payment
  plan; and a service receipt note that gates the invoice, once its milestone is complete. The payment plan pays that
  invoice less its retention, until a Retention Release frees it, and less the advance it recovers.
- Claims on the standard Sales Invoice. Get BOQ Lines lists the lines of the project's BOQ and approved variations with
  what has been claimed of each, and this period's quantities are typed. While a draft, the invoice is the claim: the
  Project Manager sends it to the client (With Client), then sets the quantities the client certified and records the
  certificate's number, date and signed copy (Certified), and Finance submits it as the invoice. A claim bills no more
  of a line than the contract has: more is a variation. Retention is not taken off the invoice; it stays outstanding
  until a Retention Release frees it. The advance is recovered through the invoice's Advances table, up to the
  contract's share of the work. The Muhick Claim and Invoice print shows each line claimed before, in this claim and to
  date, then the retention, the advance and the amount due; an invoice without BOQ lines prints its own lines. The BOQ's
  certified quantities, the project's figures and the milestone's billing status follow the claims. Supply-only
  projects invoice from the delivery note, with no claim.
- Variations, practical and full completion, the defects liability period and defects.
- Site reports, site meetings, a document register, equipment allocation and logs, warranties.
- A site report brings each milestone with its group tasks and subtasks, as on the schedule, and progress is entered on
  each task. What sits above a task adds up. Submitting moves the tasks it changed, with their status and the date they
  finished, and what they sit under follows; each task's timeline names the report, and cancelling it moves back those
  that have not moved since. A task cannot be reported finished before those it follows.

**Procurement and stores**

- Material Request raised for one or several milestones of the project (Milestones picks them; "Get Items from
  Milestones" loads what the plan lists for each and what the budget places in it, less what other requests ask for).
  Each line keeps the milestone it is for, shown on the table when the request has several; a line added by hand is
  for the milestone the budget places its item in, else the first one chosen. The budget's quantities, the milestone
  funds, the BOQ and the milestone's own page count each line in its milestone. The first milestone chosen stays on
  the request as its main one (hidden), as before;
  routed by budget status and by type of request, with a stock check. Local and international procurement are
  for projects: a request with no project, for the company's own needs, goes the administration way whoever raises
  it. A request to transfer material to a project's site store goes to that project's own Project Manager, who
  alone approves or rejects it; the Procurement Manager is told it was raised. The Procurement Manager decides it
  instead when the project names no Project Manager, when its Project Manager raised it (nobody approves their
  own), and for a transfer with no project. The storekeeper then makes the transfer from the approved request.
- Supplier Evaluation, Procurement Requisition, Purchase Order and goods received note
  approvals, supplier onboarding, specification change requests, consignment tracking for imports.
- A goods received note and a purchase invoice name their Location, from ERPNext's Location list, which whoever handles goods
  or invoices can add to from the field, and their Consignment, found from the order. Location can still be changed once they
  are submitted. The consignment's Current Location follows, and its timeline keeps the trail.
- Supplier Quotation Comparison compares the quotations of one request for quotation, approved or not, as the supplier is
  chosen from it: each line requested with each supplier's rate and amount in the company's currency, the lowest marked,
  then each quotation's totals and terms. It takes the place of ERPNext's report of that name (install.py points the
  report at this app's module), so its links stay. Create > Supplier Evaluation starts the evaluation from it. Item
  and Item Name stay in view as the suppliers' columns scroll.
- A supplier quotation made from a request for quotation (Create > Supplier Quotation on the request, or Get Items From >
  Request for Quotation on the quotation) starts with its lines unpriced, without the price list's rate, a discount or a
  pricing rule, so the supplier's own prices are typed in. Lines already on the quotation keep theirs.
- Supplier Evaluation, one per request for quotation (Create on the request, or on the comparison): the quotations side by
  side, a supplier picked for each line with the lowest valid price picked to start with, or none. A price whose quotation has
  expired cannot be picked. Each supplier chosen needs its reason, picked from a list the Procurement Manager keeps
  (Supplier Selection Reason), with details beside it. What a supplier quoted beyond the request, its transport
  say, comes with it while it supplies any line. The Procurement Officer sends it to the Procurement Manager, who approves
  every choice at once; for an administration purchase the Administration Manager sends it to the Finance Manager.
  Approval approves the chosen quotations and marks the lines chosen on them. Quotations no longer go for approval one
  by one and need no justification of their own; a quotation must answer a request for quotation to be chosen, and is
  submitted only with the supplier's copy attached, scanned or as received. An approved evaluation raises the requisition
  for its chosen lines (Create > Procurement Requisition) and, once that requisition is approved, its purchase orders
  (Create > Purchase Order); until then it shows where the requisition's approval stands.
- Procurement Report, one per material request (View on the request, or made when an evaluation of its items is
  approved): every item on one page, with the supplier chosen, rate and amount in the company's currency, lead time,
  validity and where it stands: Not Sent for Quotation, Sent for Quotation, Quotations Received, Under Evaluation, No
  Supplier Selected, Supplier Selected, On Requisition or Ordered. Then each supplier chosen with the reason, and lines
  for the officer and the Procurement Manager to sign. It is read afresh whenever it is opened or printed.
- The budget is checked on items at each step of procurement: material request, request for quotation, supplier
  quotation, requisition, order, goods received note and invoice each carry a Budget Status and Budget Check. Over a cost code
  or an item's quantity stops the requisition and the order, as Muhick Settings says. An item the budget does not hold, or
  priced above what it allows for one, is flagged for people to weigh on the evaluation, where each supplier chosen has
  its reason, and it stops the requisition and order only if the setting Item Not in the Budget or Priced Above It says
  Stop. A price alone does not lengthen the approval route. The budget's cost of an item is all its lines with approved
  revisions, per stock unit; what an approved request has covered is not counted twice. None of it prints.
- A Procurement Requisition is raised from the material request or its Procurement Report (Create on either), for the items with a
  supplier chosen, whichever suppliers they are. Get Items From > Procurement Report adds other material
  requests, and Get Items From > Supplier Quotation adds quotations. It takes only lines chosen on an approved
  Supplier Evaluation, with what their suppliers quoted beyond the request, and the reasons fill its Basis of
  Supplier Selection. Each line keeps its source, its currency and, where it has one, its material
  request; a quotation's line goes on one open requisition only. Suppliers and Payment Terms has a row per supplier
  (its lines and amount) where its payment terms and mode of payment are given; each supplier needs its terms before
  the requisition goes for approval. It prints on the business's requisition form with each supplier's terms, every
  line ticked by its supplier's way of paying. It shows each line against what was requested and budgeted.
  Create > Purchase Order raises one order per supplier, carrying its supplier's terms and the delivery it quoted (the
  longest lead time, and its quotation's incoterm and named place; where to deliver is given on the order), numbered
  in the site's own series, LOC, or IMP for an import, so the numbering goes on from the orders already raised. An order with no approved requisition cannot go for approval (Muhick Settings can relax this).
  Create > Cost Control Sheet opens the budget revision already filled with the project, items, cost codes
  and shortfall; approving the sheet raises the budget, and the requisition then passes its check.
- An approved order is emailed to the supplier with the order attached. With no address on the order's
  contact or the supplier, or no outgoing email, the officer is told to print it. Muhick Settings can make
  it print only.
- An order's Estimated Date of Arrival follows its Required By date, and then its consignment's planned arrival; the
  goods received note shows it, and a supplier's Connections list its orders still to arrive, with when each is expected
  and its consignment.
- An administration purchase, where every request behind a document is the company's own need with no project
  (Request From Administration, or a department's request with no project; the request shows Administration
  Purchase), takes its own route, decided by the Finance Manager with no step for the General Manager, who is not
  told of it. The Finance Manager approves the request. The Administration Manager issues the request for quotation,
  records the quotations and sends the Supplier Evaluation to the Finance Manager, who decides it. The Procurement
  Officer raises the requisition, which the Finance Manager alone approves whatever its value. The Administration
  Manager then issues the order, any payment request and the goods received note with no further approval; the
  Administration Manager and the Finance Manager are told of the order, and Finance of each payment request, receipt
  and invoice. A goods received note may carry a new price, with the reason, and the invoice is matched at it.
- An order says whether it is local or international, from its requisition. A payment term of Letter of
  Credit tells Finance to apply to the bank; Create > Letter of Credit on the order records it with the
  bank's other instruments, and the consignment reads it from there. The consignment holds the commercial
  invoice and packing list, and attaching the invoice tells Finance to book the reserve invoice (Create >
  Reserve Invoice). Its charges open as a Landed Cost Voucher on the goods received (Create > Landed Cost
  Voucher), less VAT and withholding tax, which the company claims back, each on the account of the landed cost of
  its name. Where the voucher's charges carry a
  Supplier (stock_addon adds one, and on submit makes each supplier's invoice), each charge takes its Payee, else
  the consignment's freight forwarder for freight and its clearing agent for the agent's fees. Those invoices
  are on the consignment and are not matched against an order.
- Landed Cost Expenses (under Setup) name each landed cost and its expense account. A new landed cost voucher starts
  with a line for each landed cost of its company, by its name and on its account, to be priced; stock_addon fills the
  voucher and drops the lines left unpriced when it is saved, and takes the accounts ticked Landed Cost Account on
  the chart while the list has none of the company's.
- A site store per project; approvals for returns from site, disposals, deliveries and customer returns.
- Material used on site is a Material Issue out of the site store. Create > Material Issue on the project, or on a
  milestone, opens one with the company, the project, its site store and the milestone filled in; it is offered to
  those who may make a stock entry, Project Managers included. A Project Manager who keeps no stores makes only that:
  a Material Issue out of a project's site store, submitted directly. Material in another store is asked for with a
  Material Request and issued by the storekeeper; transfers, receipts and disposals stay with the stores. The Project
  Manager reads the entry types, stores, items and units the issue fills in.
- A project's work in progress: material issued to a project (Material Issue) and goods delivered for it (Delivery
  Note) post to the Company's Project WIP Account under the project, not to an expense. A disposal keeps its own
  account, and goods delivered on an invoice already are a cost at once. Each invoice of the project moves what the
  project holds there to the Default Cost of Goods Sold Account on the invoice's date, by a journal entry naming the
  invoice, but for goods on delivery notes not billed yet, which wait for their own invoice. Cancelling the invoice
  cancels that entry. Every posting to the account names its project.
- The delivery note prints in the house colours, and as the Delivery and Installation Note on a Supply and Install
  project, with the installation the client accepts under the goods.

**Finance and controls**

- Cash given to a person, on a project requisition or a sales requisition, goes on their account: the Company's Staff
  Advance Account, with them as its party. Each requisition line is mapped to an expense account, from its cost code or
  type. The plan's journal entry pays their account from the line's bank and opens the accountability, with a line for each
  line requisitioned. They enter what each cost, with its receipt and the reason for any difference; Finance's verifying
  posts it to the expense accounts out of their account. If they spent less they return the rest (Record Balance Returned
  posts it back to the bank), and if they spent more the refund goes on the next plan. Their account ends at nothing, Staff
  Cash Held shows who holds what, and the Accountability Form prints it all for signing.
- Weekly or monthly payment plan from which supplier payments are raised; casual sheets, bid security requests and the
  bank fees of guarantees and bonds falling due are
  paid from it only, with a draft journal entry from the line's account to the expense account on each of the
  document's own lines, which marks the document paid when it is submitted. A line's account fills in from its
  Financial Requirement Type; a bank fee's is on its instrument. Expense claims are refunded by journal entry.
- The plan names itself from its type and period, and has a bank account to pay from, which each line can
  change. Its amounts are in the company's currency; an account in that currency can pay anything, and one in
  another currency only what is owed in that currency. The position shows what each account pays under the
  plan and what that leaves, in the account's own currency. Each line names its project or cost centre before it is
  paid and has a Comments column; the Projects section shows per project the funds held, allocated, not allocated,
  on the plan, left after it and spent. A supplier on an approved requisition can be scheduled with Get > Approved
  Requisitions, by its own terms: the advance, or the whole amount on delivery. Raise Payments makes a draft Payment
  Entry from the line's account, against the approved order, for no more than is still owed; nothing is paid to a
  supplier before its order or invoice, a subcontract advance apart, and an advance stays on the supplier's own
  payable account. A line whose document was paid by other
  means is closed as not executed, and one that cannot be raised is reported without stopping the others; Get
  leaves out payment requests whose invoice or order is paid. Once submitted the payment is linked on the line and carried along: the
  requisition shows what was paid, its order counts it, and the invoice takes it up as an advance.
- Payment requests are raised by project managers, the COO and the head of sales as well as Procurement and Finance,
  a supplier's from its order or invoice. Payment Entry remarks are written by hand, the system's wording kept when
  they are left empty. A supplier invoice is numbered in the site's own LOC or IMP series by its supplier's group
  (under one named International), as Muhick Settings names them. Every Monday Finance hears, per bank account, of
  the payments and journals not yet reconciled.
- A bank facility is named by its bank and Facility Type, and its Fees and Expenses tab shows the fees on its limit and
  the expenses a bid security drawn on it brings, which a bid security request takes when the facility is chosen (an
  expense it already has takes the facility's amount, and those of a facility chosen before go). A bid security
  line has its From and To dates and its fees per quarter and in total at the facility's rate, and an instrument is
  closed with remarks. Project Funds Statement shows when money is expected in and out.
- A supplier is paid against their EFRIS invoice: a payment of an invoice is submitted only once the invoice carries the
  supplier's invoice number and date. Most suppliers issue it only when they are about to be paid, so both can be added
  to an invoice already booked, checked for a duplicate as on a new one; an invoice paid as it is booked needs them too.
  A subcontractor's invoice made from the Service Receipt Note takes the supplier's withholding tax, as one made from an
  order does, unless the agreement says it does not apply; with tax due and no Tax Withholding Category on the
  supplier, the invoice is refused.
- Withholding tax: the report Withholding Tax Check lists what is set up and what is missing or wrong, each with what
  to do: categories with no rate in force, no account for the company or a rate about to end; tax worked out with VAT;
  local suppliers bought from with no category, or with no TIN; unpaid invoices with no withholding worked out;
  exemption certificates ignored (a TIN or category not the supplier's), ending or ended; subcontract agreements whose
  tick and the subcontractor's category disagree; clients or items that would add the tax to client invoices; and tax
  withheld but not paid to URA by the 15th. Its Set Up button creates what is missing: a category for local suppliers
  (6% on an invoice of 1,000,000 or more, before VAT) and one for non-resident suppliers (15%), each with the
  company's account, and the account for tax withheld by clients. It never changes a rate already set.
- A supplier URA exempts has an exemption certificate (WHT Exemption Certificates in the Finance Dashboard menu) at rate
  0 for its period: it is found by the supplier's TIN, which the certificate takes from the supplier, and covers any
  amount; when it ends, tax is withheld again. Finance Exceptions shows those ending within 30 days.
- Tax a client withholds is entered on the receipt: Tax Withheld by Client adds the deduction, the clients' rate (Muhick
  Settings, Billing) on the part before VAT of the invoices and orders the receipt is allocated to, to the account
  named there. The Withholding Tax Register lists it under Withheld by Clients, and the Finance Summary shows it.
- When a supplier is paid, whoever raised the order and the material request behind it, the payment request, the
  requisition, the advance or the subcontract, and the project's manager, are told. The Finance Manager hears every day
  of supplier invoices overdue.
- Journal entries are approved by the Finance Manager. The Finance Officer's own go to them; one for something approved
  already (paid from an approved payment plan, a requisition's accountability or its returned balance, an approved
  expense claim's refund) posts at once, as do the Finance Manager's own and those the system makes, such as
  depreciation.
- The Payables Sheet lists what is owed to each supplier and when it falls due: invoices booked and not yet paid, and
  orders not yet invoiced, since most suppliers invoice only when they are about to be paid. An order is due by its
  requisition's terms (on credit, its credit days after the goods came or are due; on delivery, when they come; an
  advance at once until it is paid), else by its payment schedule, and an advance paid comes off until the first invoice
  takes it up. Amounts are in the company's currency; each line shows the payment plan it is on, with totals overdue,
  due this week and on orders.
- Bank facilities and the guarantees, bonds and letters of credit drawn on them, with expiry and
  quarterly fee reminders; funds lent between projects with approval.
- Three-way match (order, what was accepted on the receipt, supplier invoice; rejected goods are not
  owed), segregation of duties across supplier creation, receipt, invoice, payment and bank details,
  quarantine stock, client-owned stock (received at no value and kept apart from the company's),
  turnaround time per approval step with alerts, and a role and permission matrix. An import's reserve
  invoice reads Awaiting Goods until they arrive; any invoice on an order is matched again when goods are
  received against it, or a receipt is cancelled, and a hold it no longer needs comes off. Prices are
  compared in the order's own currency, so a change in the exchange rate is not a higher price. The
  invoices a landed cost voucher makes for its charges are not matched: they bill goods already received.
- Approval limits by value and risk on the Procurement Requisition, the Purchase Order, the Project
  Requisition, fuel and vehicle service: the table in Muhick Settings says how far up each one goes. A
  requisition's risk is chosen, and is high whatever was chosen for a single quotation, an advance payment
  or international procurement (each can be switched off). High risk takes the full route unless the table
  has a row for it, and so does anything over budget. Orders go to the Finance Manager, then the General
  Manager. A quotation in another currency is read in the company's for the budget and the limits.
- Only the Finance Manager changes bank details, and the General Manager hears of each change. The
  Procurement Manager holds the supplier and item lists.

**Sales and bids**

- A lead screen laid out for the business, where every lead is an organisation: the organisation,
  lead type (client, main contractor or consultant), sector, type of work (one or several), source and
  the sales engineer who runs it come first, then the client's requirements and the bid's financial
  requirements (bid security, bid documents, site visit and the like) as lines, the contact person
  and the go / no-go
  decision: the submission deadline, any site visit and the money needed, then Qualified or Not
  Pursued with the reason. Only the Head of Sales decides, and the lead records who decided and when.
- Only a qualified lead becomes an opportunity. The opportunity reads the same way and takes over the
  lead's details; its types of work, one or several, are the business's own in place of ERPNext's
  sample list and come over from the lead. The first one chosen is the main type, which the list and
  the standard reports show.
- Two statuses, each moving by itself. The Opportunity Status (ERPNext's own status) is where the sale
  stands: Open while it is pursued, Won once its outcome report is approved, then Quotation and
  Converted as the quotation and the sales order follow, or Lost or Closed. It is the tag at the top of
  the opportunity and on the list ("Replied" is not used: it would close an opportunity by itself after
  a few days). The Bid Status (ERPNext's Sales Stage) is where the tender stands: Qualified, In
  Preparation (a sales requisition, a bid security request or a document), Submitted (the submission
  with its acknowledgement), Under Evaluation (its deadline has passed), Outcome Pending Approval, then
  Won, Lost, Not Pursued or Cancelled (closed before or after it was submitted); a bid's approved
  outcome stays whatever happens to the sale afterwards. It opens the Bid tab with the expected award
  date.
- Follow-up after submission: each contact with the procuring entity or client is logged on the Bid tab
  (date, who was contacted, by whom, what was learned, the next step and the next follow-up date). The
  next follow-up is due on the date the latest follow-up gives, else some days after the submission
  (Muhick Settings). The sales engineer is reminded when it is due and every three days after; a bid
  worth at least the Big Bid Value is followed up with management, its follow-up three days overdue
  going to the Head of Sales and a week overdue to the General Manager. The Bid Register shows each
  bid's next follow-up.
- The opportunity's milestones, on its first tab, from the lead to the project, each carrying a weight
  from the Opportunity Milestones list (in the CRM menu's Setup): lead qualified, bid funds issued,
  site visit done, bid security issued, the three parts of the bid ready, bid submitted, bid won,
  quotation sent, sales order confirmed, handed over to projects. The business defines its own list
  (it says when the weights in use do not add up to 100%), which every new opportunity starts from;
  the opportunity's milestones are then its own: lines are added (a sales engineer can create a new
  stage from the line), deleted, reweighted and reordered for the tender, and Reset to the List brings
  them back to the list. Each is reached as the record shows, with the date and who, or is
  ticked by hand when it is one the system cannot see; one that does not apply (no site visit, no bid
  security) counts for nothing. The Progress % is the weight reached out of the weight that applies,
  on the opportunity, its list and the Bid Register.
- The opportunity is the bid, built on the standard Opportunity: its Bid tab holds the tender (with the
  site visit's report and findings), the client's requirements each with the item proposed from the
  item master, its brand and the manufacturer's data sheet checked against it, the compliance answer
  and, for a deviation, the date it was reported to the manufacturer (the technical bid check), the financial
  requirements, the three parts of the bid, its document checklist, the submission record (date and
  time, mode, copies, who delivered it, who received it and the acknowledgement, which marks the bid
  Submitted and is flagged if late), the bid security and the outcome. A bid is submitted only when
  all three parts are ready.
- Bid documents are tracked on the opportunity's document checklist, a line each: the document, its
  status (Pending, In Progress, Ready), who prepares it (the sales engineer unless someone else is
  given it), when it is needed by (the submission deadline unless an earlier date is set), its file,
  how long a licence or certificate is valid, and remarks. The checklist starts with the document
  types marked for every bid (and the bid security when the bid has one) and can be changed for the
  tender, and Add the Usual Documents puts back those marked for every bid. A part ticks itself as
  ready once every document of that part is ready (the technical part also once every requirement is
  answered with the data sheet of its proposed item, its deviations reported to the manufacturer, and a
  required site visit has its report). The top of a bid being prepared shows the documents
  overdue, not started and in progress, and whoever prepares a document is reminded as its date comes
  up. A document is ready only with its file, and a licence or certificate only if it is still valid
  on the submission deadline. Financial requirement types are a list sales can add to; each type's
  kind decides where its lines go: costs fill in the sales requisition (with the date the money is
  needed by), whether it is started from the opportunity or the opportunity is picked on it, the bid security line sets the bid security, and contract securities go to the
  handover; the project handover takes the requirements with
  any agreed deviations, the type of work and the securities the tender asks for. Create > Sales
  Requisition raises the funds for the bid. The opportunity's list shows each bid's status,
  progress, deadline, price and margin, and the Bid Budget print gives its budget summary and
  profitability as the workbook lays them out, with the Sales, Finance and Management signatures. The
  Bid Register reports every bid with its status and
  how long it has been in it, its margin at bid and at award, what was spent on it, the project it
  became and why it was won or lost, and deadlines are reminded ahead of time. ERPNext's CRM menu
  lists the sales requisitions, bid security requests, outcome reports, the bid register and the bid
  margin comparison.
- Won and lost are reported with an outcome report (Outcome > Won or Lost on the opportunity), which
  the Head of Sales and then the General Manager approve; only then is the bid marked won or lost,
  and cancelling an approved outcome reopens it. A won bid's report reviews the margin: its BOQ priced
  at the suppliers' latest quotations for the bid (asked for from the opportunity with ERPNext's
  request for quotation), the lowest by default and any other on a line, less what was spent on the bid,
  set against the margin at bid. Not every line needs a supplier: one with no quotation takes what the bid's
  estimate has it costing, else the last purchase price, and Cost From says which; a line with no cost at
  all does not stop the report, and a banner says the margin counts it in full. The
  Bid Margin Comparison report puts every supplier's price for each BOQ line side by side. A lost bid's
  report gives ERPNext's lost reasons and competitors and who won it at what price, and Finance is
  asked to cancel its bid security.
- What winning a bid cost (its sales requisitions, the funds for its bid security and that security's
  later quarterly fees) goes to the cost of the project made from it: the project budget counts it
  under the cost code set in Muhick Settings (ADM-600, Cost of Winning the Bid), and the handover
  shows the amount.
- Sales requisitions for the cost of preparing a bid, paid through the weekly payment plan only: the
  journal entry raised from its approved plan line records the money issued, with the date it must be accounted for
  by, and the requisition shows the plan it is on. As for project requisitions, a new one is refused only while an earlier one,
  of the same person or given to them, for a project or a bid, is past that date and still not accounted for.
- Bid security requests, raised from the opportunity with their securities and the expenses of
  obtaining them (one-off or recurring) as lines: the Finance Manager approves one (the General
  Manager is told) or rejects it with the reason, after which it is amended and sent again or left
  closed while the bid goes on. The Finance Manager chooses the bank facility the securities are drawn
  on and cannot approve them if they do not fit in what it has left (its limit, less the securities
  running on it and those approved but not yet issued). Once it is approved, its funds (the one-off
  expenses and the first payment of the recurring ones) go on the weekly payment plan and are issued
  from there, and the request shows the plan it is on; Finance then records each security once the
  bank or insurer has issued it, with the recurring expenses as its quarterly fee, which the payment
  plan picks up as it falls due (Get > Bank Fees Due). A request with no expenses needs no
  funds: its securities are recorded straight after approval. All of a lost bid's securities are put
  up for cancellation.
- Sale type on the Sales Order (Stock, Project, Additions), compulsory and correctable after the order
  is submitted: project and additions orders notify the Project Manager and start the handover, from
  Create > Project Handover. The handover finds the bid through the order's quotation.

**Administration**

- Fuel requisitions with odometer readings and consumption per vehicle, vehicle service requests,
  stationery issues, service contracts and a facility maintenance schedule with reminders.

**Reports, dashboard and printing**

- Forty reports: finance summary, cash forecast, finance exceptions, project health, milestone funds and its statement per milestone, budget cash plan, project accountability, project cost, portfolio, material consumption, phase
  plan, proposed against certified valuations, procurement plan, local and import procurement plans, subcontractor plan,
  retention, equipment history, subcontractor performance, pending approvals, three-way match exceptions, role
  permission matrix, procurement status, price trends, freight forwarder performance, bid register, bid margin
  comparison, staff cash held, payables sheet, payment plan execution, withholding tax register and check, bank facility
  utilisation, resource envelope, funds needed by project, project funds statement, resource allocation register, fuel
  consumption and vehicle maintenance.
- Project Accountability takes one project requisition by requisition: what was budgeted and requisitioned, given and
  spent, the balance and who owes it, a purchase's LPO, delivery and invoice side by side, and where each stands. HR
  expense claims for the project, on its header or a line, are listed beside the add-on's own. A comment entered from
  the report goes on the document's timeline and shows beside its own remarks.
- Project Material Consumption shows quantities to one decimal and, against each item, the requests that went over
  budget or outside the current phase, with their justification. Delivered to Client is what the client took on the
  project's delivery notes, less returns, so a supply project's goods show as handed over rather than unused.
- Funds are told project by project from the postings on the bank and cash accounts, so they add up to what the banks
  hold. Resource Envelope shows each project's money, by account if wanted, Funds Needed by Project what each needs
  month by month against what it has, Project Funds Statement every movement of one project's money, and Resource
  Allocation Register what has moved between projects and is still to refund. A Resource Allocation is prepared by
  Finance or the department in need, confirmed by the Finance Manager and approved by the General Manager (one the
  Finance Manager prepares goes straight to the General Manager); when the project that owes is paid, or its refund
  date passes, Finance is told.
- A Resource Allocation may name the bank account the money is in and the one it goes to, and shows what each project
  holds in each bank; with none named it draws on the pool of accounts named in Muhick Settings (every bank and cash
  account when none are). It cannot go for approval for more than the project holds there. Its amount is in that bank's
  currency, with a rate where one is needed, and project figures stay in the company's currency. In the same bank the
  money only changes hands between the projects and nothing posts; to another bank, approval raises a draft internal
  transfer for Finance to complete, and the allocation reads Awaiting Transfer until they do. A refund works the same
  way back. Allocations made before this count in the projects' totals only, as their bank is not known.
- Funds are allocated per milestone. A Milestone Allocation, prepared by Finance or the department, confirmed by the
  Finance Manager and approved by the General Manager, sets the money a project holds aside for its milestones (or for none in particular); from an incoming
  payment, Create > Allocate to Milestones drafts one for the money received, and Finance is asked to when it arrives.
  Get Milestones suggests what to give each: first what milestones have committed beyond their allocation, then each in
  schedule order up to its budget. Only money the project holds and has not set aside can be allocated, and a line can
  take back what a milestone has not committed, to give to another. Nothing is then committed to a milestone beyond what
  it has allocated and not committed yet: an order is refused even as a draft, and a cash requisition, a casual sheet, a
  subcontract or an expense claim when it goes for approval (Muhick Settings: Off, Warn or Block). Committed counts the
  money that will go out, taxes included; an order's lines go to the milestones of their requests, and what has no
  milestone draws on the allocation tied to none. A Resource Allocation lends only what the lending project has not set
  aside. Milestone Funds reports each project's cash, what is set aside and not yet allocated, and per milestone the
  budget, allocated, committed, free to commit, paid and set aside; Milestone Funds Statement takes one project
  milestone by milestone, each allocation, commitment and payment with what is left free, and the Project Cost Report
  shows a project's funds held, allocated to milestones and not yet allocated.
- A project's Connections tab lists every document of the project in the order the work goes, from the bid to
  completion, and its Lifecycle section links the bid, quotation, handover, BOQ, budget and activity plan.
- Every table in the desk with more columns than the page has room for scrolls sideways, with a bar always in sight
  and each column wide enough to read an amount in full.
- A workspace with six number cards and two charts.
- An Operations Dashboard, with its own icon, for the Head of Operations and whoever Muhick Settings names under
  Dashboard Viewers (the General Manager too): projects running, in red, milestones overdue, material requests and
  variation orders awaiting approval, approvals waiting on operations and site reports this week, each card opening its
  list or report; the projects' health mix and their work done against time gone and budget spent; and the operations
  reports. Those named hold a role kept to the list, which their role profiles do not take away.
- A Finance Dashboard, with its own icon, for Finance and management: a section per department with live figures, each
  card opening the report or list its figure comes from. Finance: cash and bank, the lowest cash of the next thirteen
  weeks, the items needing action, receivable from clients, payable and overdue to suppliers, owed on orders not
  invoiced, staff cash to account for, bank facilities available, funds not allocated to milestones, payment plans
  awaiting approval, with the cash forecast and charts of cash by account, payables by when due, income by account and
  spending by department (cost centre, without depreciation and stock revalued) over twelve months. Taxes due to URA:
  the withholding tax and net VAT due on the coming 15th. Projects: contract value, certified and received this year,
  forecast margin, projects at risk, certificates to invoice, requisitions to account for, each project's budget against
  committed and actual cost, and its work done against budget spent and time gone. Procurement: orders placed
  this month and awaiting approval. Sales: spent on bids this year, bid securities running, bids in progress.
  Administration: fuel and vehicle servicing this month. Its menu lists the finance reports and documents and the
  standard ones (ageing, ledger, trial balance, profit and loss, balance sheet, cash flow, budget variance, profitability,
  bank reconciliation, asset register).
- The Finance Summary report gives the same across the departments for a period: each flow for the period, the period
  before (with the change, green or red as it is better or worse) and the fiscal year to date; each balance (cash, what
  clients owe, what is owed to suppliers, staff cash) at the start and end of the period from the ledgers; what
  documents still owe as it stands today; then the taxes due to URA, income by account, spending by department grouped
  under Head Office and Projects, and the costs nobody spent. Each line opens the report it comes from.
- Cash Forecast: thirteen weeks from this Monday. Expected in: client invoices by due date, certified work not yet
  invoiced on the client's credit terms (else 30 days), retention due back after the defects liability period. To go
  out: supplier invoices by due date, orders not yet invoiced by their terms, approved requisitions, casual sheets,
  claims, advances and bid securities by the date needed, refunds due, certified subcontract work, bank fees and
  running costs at the last three months' average. It shows the cash at the end of each week and the first week it
  would run short; anything overdue falls in the first week.
- Finance Exceptions lists what needs Finance: invoices held on matching or still without the supplier's invoice
  number, overdue invoices on no payment plan, overdue accountabilities, guarantees expiring within 30 days, bid
  securities to cancel, retention due back, plan lines held, approvals waiting over three days, milestones committed
  beyond their funds, a cash shortfall within four weeks, withholding tax not paid to URA, exemption certificates
  ending and withholding tax set-up to fix, each with what to do.
- Project Health: each open project's work done against budget spent and time gone, certified and forecast margin,
  Red, Amber or Green with the reasons (spending more than 15 points ahead of the work, a loss forecast or a milestone
  short of funds is Red).
- On the 10th of each month Finance hears what withholding tax and net VAT are due to URA by the 15th.
- Muhick LPO, Muhick RFQ and Muhick Variation Order are their documents' default prints. The LPO is laid out as the
  business's own: the supplier, the lines before VAT, sub-total, VAT and total, the amount in words with the payment
  terms directly under it, the delivery terms, who prepared, checked and approved it, and the notes from the order's
  terms and conditions. An import order (procurement type International) prints as the business's import purchase
  order instead, also by name as Muhick Import PO: the supplier boxed with the order's number and date, the lines in
  the order's currency, the sub-total, each charge such as the freight to the port, and the total at the order's
  incoterm and named place with the currency's sign; then the amount in words, the payment terms (the payment schedule
  as described, else the payment terms type), the delivery terms, the three signatures and the notes. The RFQ, in the
  house colours (a navy band over a mint-to-blue stripe), is addressed to the supplier it is printed or sent for: its
  address, phone, email and contact beside the request's date, required-by date and delivery terms; the lines with
  Availability, Unit Rate and Amount tinted for the supplier to fill; the sub-total, VAT and total (on an import, the
  freight to the named place under a C or D incoterm and the total at the incoterm); what the quotation must state;
  who prepared it, room for the supplier's name, signature and stamp, where to send the quotation, and the notes. The
  Variation Order gives the change in contract value and the contract value before and after, for the company and the
  client to sign.
- An "Approval Form" print format for each of the 23 documents that are submitted: the document,
  the record of who approved it and when, and signature boxes. Pick it in the print view, or make
  it the default for a document in Customize Form.

## Verification status

**This app has not yet been installed or run on a bench.** It was written on a machine with no
bench, so what has been checked is:

- every Python file compiles;
- the unit tests of the business rules pass (`python project_management_muhick/tests/test_calc.py`);
- a static checker (`tools/static_check.py`) validates every doctype, controller, custom field,
  hook path, import, workflow, form script, report, database call, workspace link, number card,
  chart and print format against the ERPNext, Frappe and HRMS 16 source and reports no errors. The checker
  was itself tested by planting known mistakes.

That does not prove that install and migrate complete, that the forms behave as intended, or that
the reports return the right figures on real data. The print template has been checked for
structure only: it has never been rendered. Expect to fix issues on first install, then test
each process end to end.

## Requirements

- Frappe 16 and ERPNext 16 (Python 3.14, as Frappe 16 requires).
- HRMS is not required.

## Install

```bash
bench get-app /path/to/this/repository
```

```bash
bench --site your-site install-app project_management_muhick
```

```bash
bench --site your-site migrate
```

```bash
bench build --app project_management_muhick
```

Install creates the roles, role profiles, custom fields, approval workflows, starter cost codes,
labour trades, the handover checklist and the supplier onboarding requirements. It is safe to run
again: it only creates what is missing.

## Set up after install

1. **Muhick Settings**
   - Projects: parent warehouse for site stores (a group), central store, goods-in-transit warehouse.
   - Invoicing: the item used on subcontract invoices. A claim's lines go to the Company's Default Income Account
     and the project's cost centre unless Finance changes them on the draft.
   - Approvals: limits by value and risk, allowed hours per approval step, escalation role.
   - Controls and Procurement and Payments: each control is Off, Warn or Block. They start on Warn.
   - On the Company, set Staff Advance Account. Give each person who takes cash an Employee record, with their user on it.
   - On the Company, set Project WIP Account (an asset account, not a stock account) under Default Cost of Goods Sold
     Account. Material issued or delivered to a project is held there, and stops until it is set.
   - Procurement and Payments: Approved Purchase Order to the Supplier is Email or Print Only. Email goes
     to real addresses as soon as outgoing email is set up, so use Print Only while testing with real
     suppliers.
   - "Project Managers Can Open Purchase Orders" is off at the start, so Project Managers do not
     see purchase prices on orders. It works on the whole document, not field by field.
   - Reminders: days of notice for bids, warranties and site reports. "Also Send Approval Alerts by
     SMS" needs an SMS gateway in SMS Settings and a mobile number on each user.
   - Procurement and Payments: Allocation Accounts (the pool resource allocation draws on; empty is every bank and
     cash account), and the Series for Local and International Purchases (LOC and IMP to start).
   - Projects: Dashboard Viewers, who besides the Head of Operations and the General Manager see the Operations
     Dashboard.
   - Buying Settings: if "Maintain same rate throughout the purchase cycle" is on, set "Role allowed to override stop
     action" to Administration Manager (or the action to Warn), so an administration goods received note can be priced
     again. Stock Settings: the head-office store as the Default Warehouse. Company: Default Buying Terms, the notes
     printed on the LPO.
2. **Withholding tax**: open the Withholding Tax Check and use Set Up. It needs the withholding tax payable account
   (a liability) and, for tax clients withhold, an asset account. Confirm the rates and the threshold with Muhick
   first. Then give each local supplier the category (the supplier list's Edit sets many at once), and record the
   exemption certificates of suppliers URA exempts.
3. **Warehouses**: set Store Type on the central store, the transit warehouse and any quarantine store.
4. **Users**: assign each user one of the "Muhick ..." role profiles.
5. **Bank facilities**: enter each facility and its limit before recording instruments against it.
6. **Cost Codes**: review the starter list against the company's budget structure.
7. **Running projects at go-live**: enter the position before go-live on the project, its BOQ
   lines and its budget cost codes.

## Things to know

- **One projects icon.** The app's icon carries everything from ERPNext's own Projects workspace
  (timesheets, activity types and costs, project types, project updates, settings and the standard
  project reports), so ERPNext's Projects icon is hidden while the app is installed. It comes back
  if the app is uninstalled; the standard workspace is still at /desk/projects.
- **Each document on its module's menu.** The app's Muhick Projects menu lists every document and
  report the app adds. Each one is also on the standard menu of the module its work belongs to,
  after the entry it follows there. Buying has Supplier Evaluation, Procurement Report and
  Procurement Requisition after Supplier Quotation, Consignment Tracking and Specification Change
  Request after Purchase Order, Supplier Selection Reasons in its set-up, and the procurement
  reports and plans with its reports. Payments, Invoicing, Financial Reports, Banking and Taxes have
  the funds, payables, finance and withholding records. Stock has stationery issues and the named
  landed costs, Expenses the reimbursement claims and the fleet, and Assets facility maintenance and
  service contracts. CRM has the sales documents, Users the Role Permission Matrix and ERPNext
  Settings the Muhick Settings. The projects module's own documents stay on the Muhick Projects
  menu, which stands in for the standard Projects one. The entries are put back after every migrate,
  since a menu is rewritten when its app updates it, and onto copies of a menu users made their
  own. Uninstalling takes them off (`MENU_ITEMS` in `setup/menus.py`).
- **No notes from other apps.** Descriptions that other apps on the site put on their fields about
  things the business does not use (such as the Sales Pro mobile app) are blanked on every migrate
  (`FOREIGN_DESCRIPTIONS` in `setup/custom_fields.py`).
- **One colour for the buttons.** On every document, standard ones included, the buttons a form adds
  to its header (Create, View and the other groups, Close, Raise Payments and so on) have the colour of
  its Save button (`public/js/muhick_common.bundle.js`).

- **Milestones come from one shared list**, ERPNext's Task Type ("Milestones (Master List)" in the
  menu). BOQ lines and the activity plan pick from it; Get Milestones adds names it does not know.
- **Milestones (phases) are standard Tasks.** A milestone is a top-level group task of the project, a
  section a group task under it and an activity a task under either, at any depth, so the Task tree,
  Gantt chart and timesheets work as usual. Every
  project task must belong to a milestone (the Task field "Milestone / Phase"). A milestone's form
  shows its activities, the items the plan needs for it against what has been requested, its budget,
  and (under Connections) its material requests, stock entries, labour, requisitions and claims. Keep standard phase lists
  in Project Templates; "Get Milestones" on a new activity plan loads the one picked, else the budget's stages. The plan sets each task's
  name, dates and weight (change them through a plan revision); progress on the activities rolls up
  through their sections to the milestone and then to the project, a longer activity counting for more
  unless it is given a weight. Give items a Default Cost Code so budget lines fill it in.

- **Workflows belong to the site once created.** Change steps or roles in the Workflow screen;
  a later migrate will not overwrite them. To recreate them from code:
  `bench --site your-site execute project_management_muhick.setup.workflows.setup_workflows --kwargs "{'force': True}"`.
- **Standard documents get approval workflows**: Material Request, Purchase Order, Purchase
  Receipt, Delivery Note, Stock Entry and Sales Invoice (a claim goes Draft, With Client, Certified, then Finance
  submits it; any other invoice Finance submits from Draft). Supplier quotations are approved through the Supplier Evaluation. A stock entry is submitted directly unless
  it is a return from a site store or a disposal. Documents that ERPNext submits by itself (for
  example automatic reorder requests) skip the approval steps.
- **Workflow emails are off** because they need an outgoing email account. Approvers get in-system
  notifications. Switch "Send Email Alert" on in each Workflow once email is configured.
- **Nobody can approve a document they raised.** The Administrator can, for support.
- **Named approvers.** Each role that decides a step has a standard User Group, "<role> Approvers"
  (Muhick Projects > Controls > Approver Groups), made empty at install. Left empty, everyone with the
  role decides, as before. Name one or more people in it and only they can approve, reject, accept
  or return at that role's steps, on every document; they alone are told it is waiting and when it is
  overdue. A transfer request waiting on a Project Manager is the project's own Project Manager's to decide,
  whatever the Project Manager group names. Each decision's own workflow condition reads the group, so this is the standard engine
  with nothing overridden; a patch added that condition to the workflows already on a site, keeping
  their own conditions. A group takes only enabled users who hold its role, and someone disabled or
  losing the role leaves it, so a step never waits on them.
- **How the budget figures are defined**
  - Committed: approved purchase order lines at full value (a closed order counts what was received
    or billed), supplier invoices raised without an order, approved subcontracts, requisitions,
    casual sheets, expense claims, company equipment held by the project at its daily hire rate,
    stock charged to the project from the company's own stores, the landed costs of goods imported
    for it, and costs Finance posts to it by journal entry.
  - Actual: supplier invoices; goods received and subcontracted work certified that are not invoiced
    yet, since suppliers often invoice only when paid; accounted requisitions, casual sheets, expense
    claims, stock charged from the stores, landed costs and journal entry costs. A journal entry goes to
    the cost code whose expense account it posts to; entries this app makes for requisitions, payment
    plans and expense claims are counted through those, and depreciation, exchange differences and
    opening entries are left out.
  - Paid: an amount kept in the currency of the supplier's account (an order's advance, an invoice
    still owed) is read in that currency, so a dollar order on a shilling account is not converted twice.
  - The Project Cost Report works each project out afresh from the transactions when it runs, with a total.
  - Available: Current Budget less Committed.
  - Forecast Final Cost: Committed plus the estimate to complete.
- **Material bought on a project's own purchase order** is committed by that order. Receive it into
  the project's site store, or send it on with "Delivery to Site" on the order, so the transfer is
  not charged to the budget a second time.

## Layout

```
project_management_muhick/
  hooks.py                 document events, scheduled jobs, form scripts
  install.py               after_install / after_migrate
  setup/                   roles, custom fields, workflows, starting data, the entries on standard menus
  overrides/               hooks on standard ERPNext documents
  utils/calc.py            business rules with no framework dependency (unit tested)
  utils/approval.py        approval alerts, turnaround log, approval routes
  muhick_projects/         project documents, budget_engine.py, reports
  muhick_procurement/      requisition, shipments, specification changes, reports
  muhick_finance/          payment plan, expense claims, bank facilities, resource allocation, funds.py
  muhick_sales/            bids, sales requisitions
  muhick_admin/            fuel, vehicle servicing, stationery, contracts, facility maintenance
  muhick_controls/         three-way match, segregation of duties, reports
  templates/print_formats/ the shared approval form layout
tools/static_check.py      development check; not loaded by the app
tools/build_desk.py        writes the workspace, sidebar, icons, number cards and charts
```

## Development checks

```bash
python project_management_muhick/tests/test_calc.py
```

```bash
python tools/static_check.py . /path/to/folder/containing/frappe-erpnext-hrms
```

The second argument is a folder holding source checkouts named `frappe`, `erpnext` and `hrms`.

## License

Proprietary. See `license.txt`.
