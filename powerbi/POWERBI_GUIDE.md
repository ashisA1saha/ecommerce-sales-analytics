# Power BI guide: E-Commerce Sales Analytics

This guide builds a four-page Power BI report on the same PostgreSQL (Neon) database that the Streamlit dashboard uses. It follows the layout approved in `dashboard/mockup_v2.html`. The measures are in `powerbi/dax_measures.dax`.

A `.pbix` file is not included: it cannot be generated outside Power BI Desktop. Following this guide takes about an hour.

## 1. Before you start

- Power BI Desktop (Windows). It is free from the Microsoft Store.
- The database loaded: `python src/data_import.py --init` finished with "Import complete".
- Your Neon connection details: in the Neon console, open the project, click **Connect**, and note the **host**, **database** (`ecommerce_analytics`), **user** and **password**. Do not paste the password into any file in this project.

## 2. Connect to PostgreSQL

1. Home > **Get data** > **More...** > search **PostgreSQL database** > **Connect**.
2. **Server**: the host from Neon (it looks like `ep-xxxx.region.aws.neon.tech`). Add `:5432` after it only if the connection asks for a port.
3. **Database**: `ecommerce_analytics`.
4. **Data Connectivity mode**: choose **Import** (see section 3).
5. OK. On the **Database** tab enter your Neon user name and password. Leave **Encrypt connection** ticked, because Neon only accepts encrypted connections.
6. In the Navigator tick all five tables: `categories`, `customers`, `order_items`, `orders`, `products`. Click **Load**.

If the connect step fails, the usual causes are a typo in the host, an expired Neon password, or the Neon database waking from sleep (wait 10 seconds and retry). Some older Power BI versions ask you to install an extra PostgreSQL component first; follow the on-screen prompt. If you still get an error, copy the full message and look it up or send it to me. I have not been able to test the connection from here.

## 3. Import or DirectQuery?

| | Import | DirectQuery |
|---|---|---|
| Speed | Fast: data is held in the report | Slower: every click queries Neon |
| DAX | All functions work | Some time-intelligence functions are restricted |
| Fresh data | Click **Refresh** | Always live |
| Fits this project? | Yes: about 10,000 rows | Not needed |

Use **Import**. With only about 10,000 order lines, the data fits easily, the report is quick, and Neon can stay asleep when nobody is using it. After you re-run the data import, press **Refresh** in Power BI.

## 4. Model: relationships

Open **Model view**. Create these relationships (drag from the "one" column to the "many" column). Each one is **one-to-many**, **single** direction (the dimension filters the fact table):

| From (one) | To (many) |
|---|---|
| `categories[category_id]` | `products[category_id]` |
| `products[product_id]` | `order_items[product_id]` |
| `orders[order_id]` | `order_items[order_id]` |
| `customers[customer_id]` | `orders[customer_id]` |
| `Dates[Date]` | `orders[order_date]` (after you create `Dates`, section 5) |

Power BI may auto-detect some of these. Check each one, and delete any extra or many-to-many relationship it invents.

The result: a slicer on Category, City, Date or Status flows down to `order_items`, which is where revenue and profit are calculated. That is the same as the SQL joins in `src/analytics.py`.

## 5. Dates table, columns and measures

Open `powerbi/dax_measures.dax` and paste one block at a time:

1. **New table** `Dates`, then mark it as a date table and sort `Month` by `Month Number` (instructions are in the file).
2. Three **new columns** on `customers`: `Delivered Orders`, `Order Group`, `First Delivered Order`.
3. The **measures**: Revenue, Cost of Goods, Profit, Margin %, Orders, Average Order Value, cancellation measures, repeat-customer measures, time intelligence.

Formatting: Revenue, Cost of Goods, Profit, Average Order Value as currency with the ₹ symbol and 0 decimals; Margin %, Repeat Customer Rate, Cancellation Rate and the MoM/YoY measures as percentage with 1 decimal.

## 6. Check the numbers before building visuals

Add a card for **Revenue** and set the **Order status** slicer to **Delivered** with all dates, categories and cities selected. For the dataset currently loaded the Streamlit dashboard and `python src/analytics.py` show:

| Measure | Expected |
|---|---|
| Revenue | 10,726,820 |
| Profit | 3,257,264 |
| Margin % | 30.4% |
| Orders | 5,509 |
| Average Order Value | 1,947 |
| Repeat Customer Rate | 38.7% |
| Cancellation Rate | 7.5% |

These match only for the data generated with seed 42 and imported as above. If you regenerate with different settings, compare against `python src/analytics.py` instead. If a number differs, fix the model before building pages.

## 7. Report pages

Use the same four slicers at the top of every page: **Date range** (Dates[Date], Between), **Order status** (`orders[order_status]`, default Delivered), **Category** (`categories[category_name]`) and **City** (`customers[city]`). Use **View > Sync slicers** so a choice on one page applies to all pages.

**Page 1: Executive Overview**
- Cards: Revenue, Profit, Margin %, Orders, Average Order Value.
- Line and clustered column chart: X axis `Dates[Year-Month]`, columns Revenue, line Profit.
- Donut chart: Legend `categories[category_name]`, values Revenue.
- 100% stacked bar: `orders[order_status]` by Orders. This chart ignores the status slicer: select it, then Format > **Edit interactions** and turn the status slicer's filter off for this visual.
- Bar chart: top 5 `products[product_name]` by Revenue (Filters pane > Top N).

**Page 2: Profitability**
- Cards: Profit, Margin %, Cost of Goods.
- Bar chart: `categories[category_name]` by Margin %, sorted high to low.
- Scatter chart: X Revenue, Y Margin %, Details `products[product_name]`, Size Units Sold.
- Table: product_name, category_name, Units Sold, Revenue, Profit, Margin %. Add data bars on Profit and a red-to-green background colour scale on Margin %.

**Page 3: Customers**
- Cards: Repeat Customer Rate, Average Order Value, Cancellation Rate.
- Stacked column chart: axis `Dates[Year-Month]`, values New Customers and Returning Customers. Leave Category on All for this chart.
- Line chart: axis `Dates[Year-Month]`, values Cancellation Rate, plus a second line of Cancellation Target.
- Column chart: axis `customers[Order Group]`, values Customers in Group.
- Table: `customers[customer_name]` and Revenue, filtered to Top 10 by Revenue.

**Page 4: Products and Cities**
- Clustered bar chart: `customers[city]` by Revenue and Profit. A map is not used, so no geocoding setup is needed.
- Treemap: Group `categories[category_name]`, Details `products[product_name]`, Values Units Sold.
- A **drill-through** page "Order detail": in its Filters pane drag `products[product_name]` and `customers[city]` into **Drill through**, then add a table with `orders[order_id]`, `orders[order_date]`, `customers[customer_name]`, `orders[order_status]`, Revenue and Profit. Right-click a product or city on any page > Drill through.

## 8. Notes and known differences from Streamlit

- A customer's missing city is stored as "Unknown", so it appears as a city in the City slicer, just like in the dashboard.
- `Order Group` and `First Delivered Order` are calculated columns: they use each customer's all-time Delivered orders, so the Date and Category slicers do not change them (a Date slicer will not change the Customers by number of orders chart). `New Customers` also ignores the Category slicer, so leave Category on All on those visuals.
- Take screenshots of the finished pages for the README ("Screenshots" section).
