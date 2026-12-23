> **ARCHIVED.** This file is a frozen legacy dump kept for historical reference.
> The active agent docs start at [docs/00-master.md](../00-master.md).

---

# Quality Matrix — User Guide

Quality Matrix is a web workspace for capturing product quality information, tracking the action items behind every finding, and recording a decision for each product and action. This guide explains every page, what each role can do, and the step-by-step workflows.

> **About the examples:** All screenshots use sample data and seeded test accounts (names starting with "E2E"). Your product names, module lists and counts will differ.

**Page names used in this guide**

| Name in the app | Also known as |
| --- | --- |
| Product Info | PYPCS / Quality Matrix submissions |
| Actionable Items | View 2 |
| Quality Product Matrix | View 3 |
| Chat (assistant "SOPMOD") | — |
| Users (admins only) | — |

The app also has legacy TI, PdO and GL-MQR pages. They are hidden from the menu and are not covered here.

## Table of Contents

- [Getting Started](#getting-started)
- [Roles and Permissions](#roles-and-permissions)
- [Navigation](#navigation)
- [Product Info](#product-info)
- [Actionable Items](#actionable-items)
- [Quality Product Matrix](#quality-product-matrix)
- [Chat](#chat)
- [Users (Admin)](#users-admin)
- [Email Notifications](#email-notifications)
- [Troubleshooting](#troubleshooting)
- [Glossary](#glossary)
- [For Administrators and Developers](#for-administrators-and-developers)

---

## Getting Started

### Accessing Quality Matrix

- **URL:** the address your administrator gives you. A local installation uses `http://localhost:5173` by default.
- **Browsers:** use a current desktop browser such as Chrome or Edge. The layout is designed for desktop screens; a window of 1280 × 720 or larger is recommended.
- **Mobile:** not designed for phones or tablets.

### Logging In

![Login page with Username and Password fields, a Submit button, Continue as Guest and Request an account links](../screenshots/01-login-page.png)

*The login page. Choose **Log In** to sign in, **Sign Up** to request access, or continue as a guest.*

1. Open the app URL. You are sent to the login page if you are not signed in.
2. Type your name in **Username**.
3. Type your password in **Password**.
4. Click **Submit**.

> **Tip:** **Continue as Guest (view only)** lets you browse without an account. Guests are read-only and see a **Log in to edit** link where editing would be possible.

### Requesting an Account

![Sign Up card with Username, Display name, Email, Password and Confirm password fields](../screenshots/02-request-account-form.png)

*The account request form. An admin reviews every request before editing is enabled.*

1. On the login page, click **Need access? Request an account** (or **Sign Up**).
2. Type a **Username**.
3. Type your **Display name**.
4. Type your **Email (optional)**.
5. Type a **Password**, then repeat it in **Confirm password**.
6. Click **Request account**.
7. Wait for an administrator to approve the request. Then use **Already approved? Log in**.

> **Tip:** Enter your work email if you will be a **ME** or **Quality Rep**. These roles need an email before an admin can approve them, and the email decides which modules you can edit (see [Roles and Permissions](#roles-and-permissions)).

> **Tip:** The Sign Up card scrolls inside itself. If you cannot see **Request account**, scroll within the card.

### Your First 5 Minutes

![Home page with the workspace search box and workspace cards](../screenshots/03-home-overview.png)

*The Home page after signing in as a TI user.*

1. Sign in and look at **Home**. The **Jump into a workspace** cards list the pages you can open.
2. Open **Product Info** to see existing tickets under **Review Submissions**.
3. Open **Actionable Items** to browse the list of actions every product is checked against.
4. Open **Quality Product Matrix** to see completion by product and module.
5. Ask **SOPMOD** in **Chat** a question about the data.
6. Open the user menu (bottom of the sidebar) and choose **Appearance** to set a theme and text size you like.

---

## Roles and Permissions

Your role is shown as a badge under your name at the bottom of the sidebar. An admin assigns it.

| Capability | Admin | TI | Quality Rep | ME | Viewer / Guest |
| --- | --- | --- | --- | --- | --- |
| **Home**, **Chat**, **Quality Product Matrix** (view and **Export CSV**) | Yes | Yes | Yes | Yes | Yes |
| **Users** page | Yes | No | No | No | No |
| **Product Info** — create a ticket and edit TI cells | Yes | Yes | No | No | No |
| **Product Info** — **Submit TI part** / **Final submit** | Yes | Yes | No | No | No |
| **Product Info** — edit ME cells and **Mark my review done** | Yes | No | Only modules where your email is the PdO owner | Only modules where your email is the PdO owner | No |
| **Product Info** — **Field options** tab | Yes | Yes | No | No | No |
| **Product Info** — delete a ticket | Yes | Drafts and **Waiting for ME** tickets | No | No | No |
| **Product Info** — edit a final ticket | Yes (creates a revision) | No | No | No | No |
| **Actionable Items** — add and edit | Yes | Yes | Yes | No (read-only) | No (read-only) |
| **Actionable Items** — delete | Yes | No | No | No | No |
| **Quality Product Matrix** — edit decisions | Yes | Yes | Only rows where your email is the PdO owner | Only rows where your email is the PdO owner | No |

How the rules work:

- **ME and Quality Rep scope is set by email.** You can edit a module only if your account email appears in that module's **PdO owner (email)** cell. This does not depend on the ticket status. If your email is not an owner anywhere, you are read-only everywhere.
- **Final tickets are locked.** Only admins can edit or delete them.
- **Mutations need an account.** Anyone can read data, but every change needs an active, admin-approved account.
- **Pending accounts** cannot edit until an admin approves them.

![Actionable Items table as an ME non-owner: no add button and no edit buttons](../screenshots/30-actionable-items-me-readonly.png)

*A read-only ME account on Actionable Items. The **+** button and the row edit buttons are absent. No banner explains this, so a missing control means your role cannot use it.*

---

## Navigation

### Sidebar

![Expanded sidebar with Home, Product Info, Actionable Items, Quality Product Matrix, Chat and the open user menu](../screenshots/04-navigation-sidebar.png)

*The sidebar with the user menu open: **Appearance**, **Change password** and **Log out**.*

| Item | Opens | Who sees it |
| --- | --- | --- |
| **Home** | Workspace launcher | Everyone |
| **Users** | Account management | Admins only |
| **Product Info** | Tickets and the matrix form | Everyone |
| **Actionable Items** | The action item catalogue | Everyone |
| **Quality Product Matrix** | Decisions per product and action | Everyone |
| **Chat** | The SOPMOD assistant | Everyone |

Click **Toggle Sidebar** in the top bar to collapse or expand the sidebar. The breadcrumb next to it shows your current page.

### Home Workspace Search

1. Open **Home**.
2. Press **/** to focus the search box.
3. Type part of a page name, for example `matrix`, `action` or `chat`.
4. Press **Enter** to open the top match.

> **Tip:** The **Getting started** card on Home can be hidden with **Hide getting started**.

### User Menu

Click your name at the bottom of the sidebar.

- **Appearance** — choose a **Colour theme** (**Midnight**, **Intel Light**, **Intel Dark**), **Text size** (**Compact**, **Default**, **Comfortable**, **Large**) and **Table rows** (**Comfortable**, **Compact**). These settings are saved in your browser only.
- **Change password** — opens a dialog.
- **Log out**.

![Appearance submenu with Colour theme, Text size and Table rows options](../screenshots/27-appearance-settings.png)

*The **Appearance** submenu. Settings apply immediately.*

#### How To: Change Your Password

1. Click your name at the bottom of the sidebar.
2. Click **Change password**.
3. Type your **Current password**.
4. Type a **New password**.
5. Type it again in **Confirm new password**.
6. Click **Change password**.

![Change password dialog with Current password, New password and Confirm new password fields](../screenshots/28-change-password-dialog.png)

*The **Change password** dialog. Click **Cancel** to close it without changes.*

---

## Product Info

Use **Product Info** to describe a product once, per module, and to move that description through TI entry, ME review and final submission.

![Product Info page with Matrix Submission, Review Submissions and Field options tabs, and an empty form](../screenshots/05-product-info-overview.png)

*The **Product Info** page before any module is chosen.*

### What You'll See

- **Tabs:** **Matrix Submission** (the form), **Review Submissions** (all tickets) and **Field options** (TI and Admin only; the number is the count of pending values).
- **Toolbar:** **Role** selector, **Show columns**, **Next missing** (or **All required filled**), and the buttons **Save draft**, **Duplicate ticket**, **Submit TI part** and **Final submit**. ME and Quality Rep see a single **Save** button instead.
- **Product fields:** **Applicable modules**, **Product Name**, **Product group email**, **NSB (Non-Synergy-Build)**, **MCP? (Y/N)**, **Foveros or Non-Foveros**, **Implementation stage - QS timeline**, **Segment**, **xVI tool type**, **Fab Technology** and **LTS ball product? (Y/N)**. A `*` marks a required field.
- **Module matrix:** a grid with one column per selected module and one row per question. Each row is owned by **TI** or **ME**.

### What You Can Do

- Create a ticket for one or more modules.
- Save a draft and come back later.
- Send the TI part to the module owners (MEs) for review.
- Fill ME cells and mark your review done (MEs).
- Final submit a completed ticket.
- Find, view, resume, duplicate or delete tickets.
- Standardize custom "Other" values in **Field options**.

### Ticket Lifecycle

```
 Draft ──Submit TI part──▶ Waiting for ME ──Final submit──▶ Final
   ▲                          │  each module owner (ME)       │
   │ Save draft               │  fills ME cells and clicks    │ locked: only an admin can
   │ (any time, even          │  "Mark my review done"        │ edit, which creates a
   │  incomplete)             ▼                               ▼ revision
                      "ME review n/m" counts up        "Rev of <id>" / "Superseded"
```

- **Draft** — only you have started it. Required fields may be incomplete.
- **Waiting for ME** — the TI part is submitted. Every module owner is emailed once. The ticket shows **ME review 0/2** style progress.
- **Final** — completed. The ticket is locked. Final submit is not blocked by pending ME reviews; the screen only warns you.

### How To: Create a Ticket and Save a Draft

![New ticket with two modules selected and the required fields highlighted](../screenshots/08-product-info-new-ticket.png)

*A new ticket after selecting two modules. Missing required fields are tinted amber and the toolbar shows **Next missing (30)**.*

1. Open **Product Info**, then the **Matrix Submission** tab.
2. Click **Select applicable modules**.
3. Tick every module the product applies to. The form unlocks.
4. Fill in the product fields marked `*`, starting with **Product Name**.
5. Type the **Product group email**. Separate several addresses with a comma or semicolon.
6. Fill in the matrix rows that belong to the **TI** role.
7. Click **Save draft**. The status line shows `Saved as draft. ID: …`.

> **Tip:** **Save draft** never needs a complete form. Only **Final submit** checks every required cell.

> **Tip:** The page does not autosave. If you leave with unsaved changes, a **Leave without saving?** dialog asks you to choose **Stay** or **Leave**.

### How To: Fill the Matrix Grid (TI)

![Module matrix grid with TI rows editable, Apply to all buttons and ME rows read-only](../screenshots/13-product-info-matrix-grid.png)

*The matrix grid as a TI user. TI rows are editable; ME rows show **Read only**. Column headers show how many required cells are missing.*

1. Scroll to the grid below the product fields.
2. Click a cell in a **TI** row and enter or choose a value.
3. For a row shared by several modules, click **Apply to all** to copy the value across selected modules.
4. For a list field, choose **Other (specify value)**, type the value, then click **Add**.
5. Click **Show columns** and tick or untick modules to show only the columns you need.
6. Click **Next missing** to jump to the next required cell that is empty.

> **Tip:** **N/A** appears where a question does not apply to a module. You do not fill it in.

### How To: Send the Ticket to the MEs

1. Save the ticket.
2. Confirm that **Next missing** reads **All required filled** (all TI required cells are done).
3. Click **Submit TI part**. The status changes to **Waiting for ME**.

The owner of each module (the person whose email is in **PdO owner (email)**) receives an email. See [Email Notifications](#email-notifications).

### How To: Track and Edit an Existing Ticket (TI)

![Product Info ticket as TI: Waiting for ME banner, ME review 0/2 progress, Final submit button](../screenshots/09-product-info-ticket-ti-view.png)

*A ticket in **Waiting for ME**. The banner shows the ticket ID, **ME review 0/2** and one pill per module. Hover a module pill to see its owner.*

1. Open **Review Submissions**.
2. Find the ticket with **Search submissions** or a status tab.
3. Click **Continue Editing**.
4. Check the **ME review** progress bar and module pills.
5. Click **New Submission** in the ticket banner if you want a blank ticket instead.

> **Tip:** **Duplicate ticket** is available only for saved drafts. It makes a new draft from the current data.

### How To: Review a Ticket as a ME

![ME view of a ticket with an enabled Save button, Next missing and Mark my review done](../screenshots/10-product-info-ticket-me-view.png)

*A module owner's view. TI fields are read-only. **Save**, **Next missing** and **Mark my review done** are available.*

1. Open the link in the notification email, or open **Review Submissions** and click **Continue Editing** on the ticket.
2. Find the column for your module in the matrix grid.
3. Click **Next missing** to jump to each empty required ME cell.
4. Fill the ME cells in your module.
5. Click **Save**.
6. Click **Mark my review done** when all required ME cells of your modules are filled.

![ME editable cells: only the owned module column has input controls](../screenshots/14-product-info-me-editable-cells.png)

*A module owner's grid. Only the owned module's ME rows are editable; the other module shows **Read only**, and TI rows are fixed.*

> **Tip:** Marking a module done fails while a required ME cell for that module is empty. Fill it, save, and try again.

![Read-only ME view: Save and Next missing disabled, no Mark my review done button](../screenshots/11-product-info-readonly-me.png)

*A ME who owns no module on this ticket. **Save** and **Next missing** are disabled, **Mark my review done** is absent and every cell reads **Read only**. This is expected; see [Troubleshooting](#troubleshooting).*

### How To: Final Submit

1. Open the ticket (status **Waiting for ME** or **Draft**).
2. Click **Final submit**.
3. If the app lists missing required cells, fix each one. Use **Next missing** to find them.
4. Click **Final submit** again. The status line shows `Matrix submitted successfully. ID: …`.

> **Tip:** **Product group email** is required for final submission. A draft saves without it.

> **Tip:** Final submit is not blocked by pending ME reviews. Check the **ME review** bar first so you do not finalize before owners have finished.

### How To: Revise a Final Ticket (Admin)

Final tickets are immutable for everyone except admins.

1. Open **Review Submissions** and select the final ticket.
2. Open it for editing. The banner reads **Editing final submission**.
3. Optionally type a **Reason for edit (optional)**.
4. Change the values you need.
5. Click **Final submit**.

The save creates a new ticket labelled **Rev of `<old id>`**. The original stays final and is marked **Superseded**. Resaving a final ticket sends no notification email.

### Review Submissions

![Review Submissions table with status tabs, search, and View, Continue Editing and Delete actions](../screenshots/06-product-info-review-submissions.png)

*The **Review Submissions** table. Filter by **All**, **Draft**, **Waiting for ME** or **Final**. **Rev of …** and **Superseded** badges mark revisions.*

1. Click the **Review Submissions** tab.
2. Type in **Search submissions**, or click a status tab.
3. Click a column heading such as **Created At** or **Product** to sort.
4. Click **Refresh** to reload the list.
5. Click **View** to open the details, **Continue Editing** to resume, or **Delete** to remove a draft or waiting ticket (if your role allows it).

> **Tip:** If the **Delete** button is cut off on a narrow window, scroll the table to the right.

![Submission Detail panel with a side-by-side table of every module's answers](../screenshots/07-product-info-submission-detail.png)

*The **Submission Detail** panel. It lists every answer per module, including each module's **PdO owner (email)**, and an **Edit history** section.*

### Field Options (TI and Admin)

![Field options tab with Pending, Approved, Mapped and Rejected filters and Approve, Map to existing and Reject buttons](../screenshots/12-product-info-field-options.png)

*Custom "Other" values that users typed in, waiting for review.*

When someone chooses **Other** and types a custom value, it appears here as **Pending**.

1. Open the **Field options** tab.
2. Click **Pending**, **Approved**, **Mapped**, **Rejected** or **All** to filter.
3. Read the **Used in** column. Click **View submissions** to see which tickets use the value.
4. Click **Approve** to accept the value as a standard option.
5. Click **Map to existing** to replace it with an existing option.
6. Click **Reject** to refuse it.

---

## Actionable Items

Use **Actionable Items** to browse, search, add and edit the catalogue of actions that products are checked against. Each action carries applicability rules (package, segment, Foveros, and so on).

![Actionable Items table with module tabs and a search box](../screenshots/15-actionable-items-overview.png)

*The **Actionable Items** page, here showing the **HDMx** tab.*

### What You'll See

- **Module tabs** with item counts, such as **HDMx (57)**.
- **Search action items** and a gold **+** button (**Add new item**) if you may add items.
- A table with **#**, **Event ID**, **Actionable item**, **Module**, **Reference**, **Description**, an **Applicability (Product Info questions)** group and, further right, **Update by**, **Scenario** and **Updated at**.
- A pencil button (**Edit item NBr# …**) on each row if you may edit, and a trash button (**Delete item NBr# …**) for admins.
- A footer with **Rows per page**, the **Showing** range, **Previous** and **Next**.

### What You Can Do

| Action | Admin | TI | Quality Rep | ME | Viewer |
| --- | --- | --- | --- | --- | --- |
| Browse, search, filter | Yes | Yes | Yes | Yes | Yes |
| Add an item | Yes | Yes | Yes | No | No |
| Edit an item | Yes | Yes | Yes | No | No |
| Delete an item | Yes | No | No | No | No |

### How To: Search and Filter

![Foveros column filter open with All, Foveros, Non-Foveros and NA options](../screenshots/16-actionable-items-column-filter.png)

*A column filter. Choose one or more values, or type text for text columns.*

1. Click a module tab, for example **HDMx**.
2. Type in **Search action items** to match across the table.
3. Click the filter icon in a column heading.
4. Choose a value, or type text after **Contains...** in a text column.
5. Click **Clear filter** to reset that column.

![Filtered table with a Filters bar, a removable chip and Clear all](../screenshots/17-actionable-items-active-filters.png)

*Active filters appear as chips above the table. Click **×** on a chip to remove it, or **Clear all**.*

> **Tip:** Click **Show more** on a long **Actionable item** or **Description** cell to read the full text.

### How To: Add an Item

![Add new item dialog with item, event ID, reference, module and applicability fields](../screenshots/18-actionable-items-add-form.png)

*The **Add new item** dialog. Fields marked `*` are required. The dialog scrolls.*

1. Click **+** (**Add new item**).
2. Type the **Actionable item**.
3. Type the **Reference**.
4. Choose one or more values in **Module**.
5. Optionally fill **Event ID**, **Description**, **AR follow up** and **Scenario**.
6. Set the applicability fields (**Package**, **Bare die / Lid**, **Foveros**, **Segment**, **xVI tool type**, **LTS ball**).
7. Scroll down and click **Add item**.

> **Tip:** Choosing **All** in an applicability field replaces any other selections in that field.

> **Tip:** **Event ID** is limited to 50 characters and cannot contain `|`.

### How To: Edit an Item

![Edit item dialog with the existing values filled in](../screenshots/19-actionable-items-edit-form.png)

*The **Edit item NBr# 1** dialog, pre-filled with the current values.*

1. Find the row you want.
2. Click the pencil button on that row.
3. Change the fields you need.
4. Scroll down and click **Save changes**.

The **Update by** column always shows who last changed the item.

### How To: Delete an Item (Admin)

![Admin view of Actionable Items with edit and delete buttons on every row](../screenshots/29-actionable-items-admin-actions.png)

*Admins see both the pencil and the trash button on each row.*

1. Find the row.
2. Click the trash button (**Delete item NBr# …**).
3. Confirm the deletion if asked.

> **Tip:** The comparison with the previous screenshot is the quickest way to see your role: TI and Quality Rep see only the pencil; ME and Viewer see neither.

---

## Quality Product Matrix

Use **Quality Product Matrix** to see, for each product and module group, the decision on every applicable action, and how complete the review is.

![Quality Product Matrix with legend, module tabs, overall completion and the product-by-action table](../screenshots/20-quality-matrix-overview.png)

*The **Quality Product Matrix**. Product rows run down the left; action columns run across.*

### What You'll See

- **Legend:** **Yes** (green), **Pending (CP)** (red), **No Go with approval** (blue), **NA** (dark gray) and **Draft** (muted green). **Evidence required for No Go decisions** is shown beside it.
- **Module tabs:** **All** plus one tab per module group, each with a product count.
- **Toolbar:** **Needs review only**, **Search product, ProdGroup3, module** and **Export CSV**.
- **Overall banner:** **Completion** and **Proliferation** percentages for the current tab, plus a line such as `0 of 4973 applicable actions decided`.
- **Product columns:** **Product**, **Module**, **Package**, **Bare die / Lid**, **Segment**, **Fab Technology** and **% Done**.
- **Action columns:** one per action, headed by its Event ID, with a **Details** button and a proliferation figure.
- **Cell values:** **NA auto** means the action was marked not applicable automatically from the product's Product Info answers. Wide text can be truncated, for example `Pen…` for Pending.

### Decision Statuses

| Status | Meaning | Rule |
| --- | --- | --- |
| **Yes** | The action is done for this product. | Final decision needs a comment. |
| **Pending (CP)** | Not decided yet. A cell with no saved decision also reads Pending. | Counts as open. |
| **No Go with approval** | The action will not be done, with approval. | Final decision needs a comment **and** at least one evidence file. |
| **NA** | The action does not apply. | Final decision needs a comment. Excluded from completion. |

**Completion** = (Yes + No Go) ÷ (applicable actions − NA).

**Draft or final:** a draft decision may have an empty comment and is shown with the **Draft** marker. A final decision needs a comment. Clearing a draft cell removes the draft.

### How To: Record a Decision

![Product decision editor with Status, Comment and Evidence Attach for each action](../screenshots/21-quality-matrix-cell-editor.png)

*The product decision editor. Each action has a status, a comment and an **Attach** button for evidence.*

1. Click a module tab, then find your product. Use **Search product, ProdGroup3, module** if the list is long.
2. Click the product's pencil button, or click a decision cell. The product editor opens at that action.
3. Choose a status in the status dropdown: **Yes**, **Pending (CP)**, **No Go with approval** or **NA**.
4. Type a **Comment when reviewed**.
5. For **No Go with approval**, click **Attach** and choose an evidence file.
6. Repeat for other actions of the product if needed.
7. Click **Save draft** to keep work in progress, or **Save** to record final decisions.

> **Tip:** **Save draft** and **Save** stay disabled until you change something.

> **Tip:** Only users allowed to edit the row see the pencil and clickable cells. Others see plain badges.

### How To: Find What Needs Attention

1. Tick **Needs review only** to hide rows that are already complete.
2. Open the **% Done** column menu and choose **Sort ascending** to put the least complete rows first.

![% Done column menu with Sort ascending, Sort descending, Filter and Clear filter](../screenshots/22-quality-matrix-filters.png)

*A column menu. Every column heading offers sorting and filtering, including the numeric **% Done**.*

3. Use the column filter on an action to show only rows with a given status.
4. Click **Clear filter** to reset a column.

### How To: Export CSV

![Export CSV icon button with its tooltip, next to the search box](../screenshots/23-quality-matrix-export.png)

*The **Export CSV** button is an icon only; its name appears on hover.*

1. Set the module tab, search and filters you want.
2. Click the download icon (**Export CSV**) next to the search box.
3. Open the downloaded file in a spreadsheet application.

Every signed-in role can export. Cells with no decision are exported as **Pending**, and the export includes whether each decision is draft or final.

---

## Chat

Use **Chat** to ask the SOPMOD assistant questions about modules, solutions, action items, submissions and XRB cases.

![Chat page with the SOPMOD greeting, suggested prompts and a question with its answer](../screenshots/24-chat-overview.png)

*A conversation: the question "How many action items are there?" and SOPMOD's answer from the data.*

### What You'll See

- A **Ask SOPMOD** header with four suggested prompts, for example **Summarize the View 2 action items.**
- The conversation, with the assistant's greeting first.
- A message box at the bottom. A note under it says answers come from the current project data files and may lag a few minutes.

### How To: Ask a Question

1. Open **Chat**.
2. Click a suggested prompt, or click the message box and type your question.
3. Press **Enter** to send. Press **Shift + Enter** for a new line.
4. Wait for the answer. It can take several seconds.
5. Click **Stop loading** if you want to cancel a response in progress.

> **Tip:** Name the module or product in your question for a more precise answer.

> **Tip:** SOPMOD answers only from the project's data. It can lag a few minutes behind recent edits, so check the source page for anything urgent.

---

## Users (Admin)

Admins use **Users** to approve account requests and manage access. Other roles do not see it; opening `/admin/users` directly shows `403 · Access denied`.

![Users page, Pending tab, empty](../screenshots/25-admin-users-pending.png)

*The **Users** page with the **Pending** sub-tab selected. It is empty when there are no requests.*

### What You'll See

- Top tabs: **Users**, **Activity** and **Dashboard**.
- Status sub-tabs with counts: **Pending**, **Active**, **Rejected** and **Disabled**.
- A search box (**Name, username, or email**) and a table with **Username**, **Name**, **Email**, **Role**, **Status** and **Actions**.

### How To: Approve an Account Request

1. Open **Users** from the sidebar.
2. Click the **Pending** sub-tab.
3. Find the request. Search by name, username or email if needed.
4. In **Actions**, open the **Approve as...** dropdown.
5. Choose the role: **Admin**, **TI**, **Quality Rep**, **ME** or **Viewer**.
6. Click **Confirm** in the dialog titled **Approve [display name]?**.

To refuse a request, click **Reject** and confirm.

> **Tip:** ME and Quality Rep accounts need an email before approval or role assignment. Check that it matches the address in the module's **PdO owner (email)** cell, because that email controls what they can edit.

### How To: Change a Role or Disable a User

![Active users with role dropdowns and Disable buttons](../screenshots/26-admin-users-active.png)

*The **Active** sub-tab. Your own row shows **Your account** and cannot be changed.*

1. Click the **Active** sub-tab.
2. Find the user.
3. To change the role, open the **Role** dropdown and choose **Admin**, **TI**, **Quality Rep**, **ME** or **Viewer**.
4. To remove access, click **Disable**.

> **Tip:** You cannot change your own role or disable your own account, so there is always at least one working admin.

The **Activity** and **Dashboard** tabs sit next to **Users** and are also admin-only.

---

## Email Notifications

The app emails people at these points of the ticket workflow:

| When | Who is emailed |
| --- | --- |
| A TI clicks **Submit TI part** (status becomes **Waiting for ME**) | Each module owner (PdO owner), once |
| Every module that has an owner is marked reviewed | The TI who submitted the ticket ("ready for final submit"). If that TI has no email, the admins are emailed |
| A draft becomes **Final** | Notification once, like any draft-to-final save |
| A final ticket is resaved as a revision | Nobody |

Each **Waiting for ME** cycle emails the TI once. Leaving **Waiting for ME** or creating a revision resets the review marks.

> **Tip:** Email links open the ticket and the module directly (for example `…/product-info?submission=<id>&module=STHI`). If your installation has no mail server configured, no emails are sent; ask your administrator.

---

## Troubleshooting

### Everything on a ticket is "Read only" and Save is disabled
**What it means:** Your account is a **ME** (or **Quality Rep**) whose email is not in any **PdO owner (email)** cell of this ticket, or your role is **Viewer**. The app shows no explanation.
**How to fix:** Open **Submission Detail** and check the **PdO owner (email)** row. Ask an admin to correct your account email, or ask the TI to add you as the owner.

### Mark my review done is missing
**What it means:** The button is shown only to the module owner (or an admin) while the ticket is **Waiting for ME**.
**How to fix:** Check the ticket status and your ownership as above.

### "Submit failed - N required cells are missing"
**What it means:** **Final submit** needs every required cell. The message lists them by module.
**How to fix:** Click **Next missing** to jump to each empty cell. Fill them, then click **Final submit** again.

### Final submit is rejected for the Product group email
**What it means:** The **Product group email** is empty or invalid. It is required for final submission.
**How to fix:** Enter a valid group or distribution-list address. Separate several with a comma or semicolon. Drafts save without it.

### The toolbar says "All required filled" but the form is empty
**What it means:** Before you choose **Applicable modules**, the app has no required cells to count.
**How to fix:** Click **Select applicable modules**. The button changes to **Next missing (n)**.

### I cannot see the matrix grid under the product fields
**What it means:** On a short window (around 720 px high) the product fields can fill the whole screen.
**How to fix:** Zoom the browser out (Ctrl and minus) or use a taller window, then scroll to the grid.

### "Leave without saving?"
**What it means:** The ticket has changes that have not been saved. Despite what Home suggests, Product Info does not autosave.
**How to fix:** Click **Stay**, then **Save draft** (or **Save** for MEs).

### A conflict message with a "Reload latest" button
**What it means:** Someone else saved the ticket after you opened it.
**How to fix:** Click **Reload latest**, then reapply your changes.

### "Only admins can edit final submissions"
**What it means:** Final tickets are locked.
**How to fix:** Ask an admin to revise the ticket. The result is a new ticket labelled **Rev of `<id>`**.

### **Save draft** and **Save** are greyed out in the product editor (Quality Product Matrix)
**What it means:** Nothing has changed yet.
**How to fix:** Change a status, comment or evidence file. The buttons then enable.

### A No Go decision will not save
**What it means:** A final **No Go with approval** needs a comment **and** an evidence file; every final decision needs a comment.
**How to fix:** Type a comment and click **Attach** to add the evidence, then click **Save**.

### The Sign Up button is not visible
**What it means:** The **Sign Up** card scrolls inside itself.
**How to fix:** Scroll within the card to **Request account**.

### Pages are empty, Chat does not answer, or the app cannot be reached
**What it means:** The backend, its data folder or the chat service may be unavailable.
**How to fix:** Try again in a minute, then contact your administrator. They can use the Troubleshooting section of the [README](../../README.md).

---

## Glossary

| Term | Meaning |
| --- | --- |
| **TI** | Role that creates tickets and fills the TI rows of the matrix. |
| **ME** | Role that reviews tickets and fills the ME rows for modules whose PdO owner email matches the account. |
| **PdO owner** | The person in the **PdO owner (email)** cell of a module. Their email decides ME edit rights for that module. |
| **Quality Rep** | Role with the same owner-scoped scope as ME, who can also add and edit action items. |
| **Module / module group** | A product area such as STHI, LCBI or HDMx. HDMx modules (for example **HDMx_Class**) are grouped under **HDMx** in Quality Product Matrix. |
| **Ticket / submission** | One saved Product Info record, identified by an ID. |
| **Revision** | A new ticket created when an admin edits a final ticket. It shows **Rev of `<id>`**; the original shows **Superseded**. |
| **Action item / actionable item** | A check a product must pass. Listed in Actionable Items (View 2). |
| **Event ID** | An optional identifier on an action item. |
| **NSB** | Non-Synergy-Build. A Product Info field. |
| **MCP** | Multi-chip package flag (Y/N) in Product Info. |
| **PYPCS** | Internal name for the Quality Matrix submissions (Product Info) and its API. |
| **XRB** | Case records that the Chat assistant can summarize. |
| **ProdGroup3** | The product group identifier shown beside a product name. |
| **View 2 / View 3** | Internal names for Actionable Items and Quality Product Matrix. |
| **SOPMOD** | The Chat assistant. |

---

## For Administrators and Developers

Installation, configuration, data locations, mail (SMTP) setup and deployment are described in the [README](../../README.md). Backend and frontend rules are in `hackathon-backend/AGENTS.md` and `hackathon-frontend/AGENTS.md`.

