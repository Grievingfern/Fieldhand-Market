FIELDHAND MARKET
Windows prototype for buying and relisting FFXIV materials on a private server

START HERE

1. Extract the entire ZIP. Run Start.cmd. Use Python 3.10 or newer with
   Tcl/Tk installed. There are no pip packages. Leave the console open.
   https://www.python.org/downloads/windows/

2. Select Run practice. The first screen uses invented prices. The demo
   buys and lists three stacks if the default limits are unchanged. The
   projected net is only earned if those listings sell at the asking price.

3. For game screens, install Tesseract OCR 5 with English data. A Windows
   installation option in PowerShell is

       winget install --id tesseract-ocr.tesseract --exact

   Restart Fieldhand Market after installing. The app checks the usual
   Tesseract-OCR folders and the PATH environment variable. Run TestOCR.cmd
   to read a synthetic market board, buy and list on that fake board and
   verify the result. This test never interacts with your game.

4. In Limits, set your server's buyer and seller fees, visible watch list
   rows and available empty retainer listing slots. Start with one row, one
   slot, one sweep and a low stack limit for the first real trade. The
   maximum allowed spending is 100,000 gil per run, including buyer fees.

5. In Screen setup, map screens 1–3. Run Scan market and compare the prices,
   quantities and history against the game. Scan navigates with mouse clicks
   but never intentionally submits a purchase or listing.

6. Map screens 4–6 and navigation 7–8. Save the map. Run Scan market again.
   Start auto-trade asks for permission for that one run, then gives you
   five seconds to focus your game with the watch list open.

STOP WITH F9 OR ESC. Changing focus also stops a live run. A stop cannot undo
a purchase or listing already sent. Inspect Orders after any interruption.

WHAT YOUR CLIENT NEEDS

* The game must run on Windows in a visible borderless or windowed session.
  The supported window class is FFXIVGAME. Exact titles FINAL FANTASY XIV
  and FFXIV are also recognized. Use normal desktop permissions.
* This version uses the visible game UI. It does not contact a public
  market feed, sign into your account or require a private server API.
* Prepare a stable Wish List or similar item list with at least two visible
  rows. Use the same order and scroll position each time. The bot chooses
  among the first 1–10 configured rows, one whole lowest-priced offer per
  item. It does not search every item on the server.
* Choose actively traded plain materials with English names, no quality
  variants and no existing stacks in your bags. The listed item name must
  also appear on the checkout and sale screens. Use whole numbers with
  optional thousands commas. The reader does not distinguish HQ symbols,
  melds, custom icons or condition differences.
* Both the market board and retainer must be reachable from one spot, or
  your client must offer equivalent menus. Keep the camera and HUD fixed.
  The bot navigates by mapped clicks. It cannot walk between locations.
* Leave a known first empty inventory slot. Make sure a new purchase will
  land there. Keep other inventory operations, sorting and chats closed.
  Have enough free listing slots. Avoid existing listings for these items.
* Required interfaces include checkout with quantity and final total, a
  visible wallet balance before and after buying, an editable per-unit sale
  field, and a posted list showing name, quantity and unit price. Each
  submission must use a single final button. A different server UI may
  need code changes. Never map an unrelated control to force a match.
* Keep the run supervised. A mistaken capture or click can lose gil. The
  cap applies to totals the program reads and verifies. There is no
  server-side spending lock or guarantee that OCR will read every digit.

SCREEN SETUP

Use the drop-down at the top of Screen setup to select a panel. Open that
panel in the game. Return here, select Capture in 5s, then switch back to
the game and leave the pointer off all labels. After five seconds, return
to Fieldhand. Scroll horizontally with Shift + mouse wheel or the scrollbar.

For each field, click its name on the left and drag a box around it on the
frozen picture. A plus sign indicates a mapped field. Redraw a box to
replace it. Use Check selected field to test the image or compare two text
readings. The displayed number must match the game exactly. Save & close
writes your changes. The window X discards unsaved mapping changes.

For numbers, include space for longer values but exclude icons, labels,
other columns and adjacent rows. For changing names, leave enough room
for the longest name. For buttons, select only the stable text or icon.
The center of a button box is the click target. Choose high-contrast text
and enlarge the HUD if confidence is low. Do not move panels afterward.

1   WATCH LIST
    Select the unchanging heading, first item name and second item name.
    The second name measures row spacing, even when scanning just one row.
    Mark both names with boxes of the same height. Check that the first
    item opens its offers with one left click. Closing offers must return
    to this same list.

2   LISTINGS
    Sort by unit price, cheapest first. Map the name, top unit price, top
    stack quantity, second unit price, History control and close control.
    Clicking the top unit price must open a confirmation prompt. Never
    use a one-click purchasing mode. At least two offers are required.

3   HISTORY
    Use the five latest completed sales, newest at the top. Mark the first
    unit price, first quantity, second price and close control. Match the
    height of the two price boxes. The program repeats the first price and
    quantity boxes down the table using the measured vertical spacing.
    Close history must return to current offers. Make a scan at this point.

4   CHECKOUT
    Open a purchase prompt manually without confirming it. Mark item name,
    quantity, final price including tax, HUD gil balance and the final
    purchase button. The wallet position must stay visible when the prompt
    closes. Cancel this setup prompt manually. If your client lacks the
    required details, stay in scan mode.

5   SELL FORM
    Open the retainer sale form with a sample item you already own. Mark
    the item name, quantity, editable unit price, a harmless form heading
    and the final list button. The price field must support Ctrl+A and
    typed digits. Clicking the heading must remove keyboard focus and
    leave the price visible. The bot checks the entire purchased quantity
    and reads the price back before posting. Cancel the setup form.

6   POSTED ITEMS
    Use your retainer's market listing view. Map the heading, first row
    name, quantity, unit asking price and second row name. The second name
    measures row spacing. The name, exact quantity and exact asking price
    of a newly posted stack must be visible without scrolling. The bot
    searches up to 20 visible rows before flagging an unverified submission.

7   TO RETAINER
    Teach the clicks from the screen immediately after buying to the
    populated sell form. Reproduce the starting UI manually. For each
    step, pick Left, Right or Double, set a wait in seconds, capture the
    screen and drag a box around a distinctive, unchanging landmark on
    that screen. Then click the intended target on the frozen picture.
    This records the step. Perform it manually in the game and capture the
    next screen. Repeat. Remove last step fixes mistakes.

    A typical path closes the market, opens the summoning bell, selects a
    retainer, opens inventory sales, right-clicks the known inventory slot
    and selects the option to list that item. Use a fixed inventory label
    as the landmark when the slot's icon will vary. End at the sell form.
    Never record a purchase, price edit or final listing confirmation in
    a navigation path. The program handles those actions separately.

8   BACK TO MARKET
    Record clicks from the posted-items view to the original watch list.
    Include menu exits, reopening the board and opening the list. The same
    landmarks, camera and menu positions must remain visible between runs.
    Leave enough time after each click for the next screen to open.

If a panel loads slowly, increase the delay under Limits. If the app
cannot verify a landmark or the screen has moved, it stops. Restore the
layout before trying again. The app does not bypass unsupported screens.

HOW IT DECIDES WHAT TO BUY

Default limits are 100,000 gil per run, 40,000 per stack, 1,000 minimum
net gil per stack, 15 percent minimum return, 5 percent assumed buyer and
seller fees, three free listing slots and three sweeps 60 seconds apart.
The per-run budget never increases when another item sells.

For each visible item the program reads the two lowest current unit
prices, the first stack size and five completed sale prices and quantities.
It picks the lowest of these resale targets.

  * One gil below the second active unit price.
  * 97 percent of the median completed unit price, rounded down.
  * The second-lowest of the five completed unit prices.

It deducts both fees from the trade and rejects oversized stacks compared
to recent purchases, volatile prices, inadequate profit or insufficient
budget. It tests combinations of qualifying stacks to maximize projected
net gil within the remaining budget and slot count. Select any table row
to see its five historical prices. The app reads quantities, not the age
of sales. Check that the history is recent. Rarely traded items can tie
up gil even if the projection looks attractive.

Auto-trade rescans at the start of the run. New qualifying offers can
differ from the preview. Before each purchase, it reopens the item,
rechecks the first two prices and history, verifies the final quantity,
total and balance, then saves the reservation. A price change causes the
trade to be skipped or stopped. It verifies the wallet decrease, moves to
the retainer, checks the item, types and verifies the unit price, submits
the listing, checks the resulting row and returns to the market. It can
repeat until a spending, listing or sweep limit is reached. It does not
cancel, undercut or reprice items after posting.

ORDERS AND RECOVERY

Orders shows live activity only. There is no automatic collection of gil.
When a stack sells, select the order and use Record proceeds to enter the
total actually received AFTER seller fees. Realized profit equals those
proceeds minus purchase cost. A verified loss may be recorded as zero
proceeds. A pending listing remains excluded from new purchases of that
item until you record the outcome. Listed does not mean sold.

An interrupted run leaves a durable record before submitting a purchase.
Check the game, inventory, gil balance and retainer before updating it.

  RESERVED   Confirmation might have gone through. Choose No purchase
             only after verifying that the wallet was never charged.
  BOUGHT     The wallet changed. Verify the inventory. If necessary, list
             the stack manually and choose Verified listed.
  POSTING    Check the retainer before doing anything else. A duplicate
             submission is never attempted automatically.
  LISTED     The listing is pending a buyer. Record actual proceeds later.
  SOLD       Closed with a recorded payout. VOID means no purchase.

Unresolved orders block new live purchases until reconciled. The session
log shows status messages. Practice uses a separate in-memory exchange.

FILES AND DIAGNOSTICS

Local settings and small grayscale landmark samples are saved in
%LOCALAPPDATA%\FieldhandMarket\market.json. Live order history is in
orders.sqlite in the same folder. Full game screenshots stay in memory.
Keep your own layout private. Never load an untrusted mapping. Back up
the folder before changing machines. Deleting the order database also
removes the duplicate-order protection.

To launch with game controls disabled, run py -3 main.py --practice.
For the offline unit tests, run py -3 -B -m unittest discover -s tests -v
from the extracted folder. TestOCR.cmd also exercises the actual local
text reader on synthetic game panels. The Windows game and your private
server have not been tested here. Different UI versions can require
changes to screen.py or desktop.py.

Reference material for the standard game interface and installation
https://na.finalfantasyxiv.com/uiguide/item/item-want/market_favorite.html
https://na.finalfantasyxiv.com/uiguide/item/item-history/market_price.html
https://na.finalfantasyxiv.com/uiguide/item/
https://github.com/microsoft/winget-pkgs/tree/master/manifests/t/tesseract-ocr/tesseract
