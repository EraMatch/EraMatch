from . import lines

BANK = {
    "tools": ["Git", "Jupyter", "Metabase", "Power BI", "Great Expectations", "MLflow", "Kafka", "BigQuery", "pandas", "scikit-learn"],
    "summaries": lines("""
        Data engineer who wants a number to have one definition and a pipeline that can be rerun without fear.
        I build Airflow and dbt pipelines and spend a fair share of my time explaining where a figure came from.
        Analytics engineer moving into machine learning, strongest in SQL and honest about the rest.
        Data professional with a statistics background, interested in forecasting and in data quality checks that people actually read.
        Engineer who started as an analyst and got tired of fixing the same spreadsheet every Sunday.
        Data and ML engineer focused on getting models out of notebooks and into scheduled, monitored jobs.
    """),
    "senior": lines("""
        Rebuilt the {product} revenue models in dbt, ending a monthly argument between finance and product about two totals.
        Cut the nightly warehouse run from 5 hours to 50 minutes by making the large tables incremental.
        Designed a churn model for {product} that the retention team uses to call about 400 customers a week.
        Added 120 data tests that fail the pipeline before a wrong figure reaches the dashboard.
        Moved event ingestion from hourly batch files to Kafka, bringing freshness to under five minutes.
        Planned and ran an 18 month backfill in monthly slices without delaying the daily jobs.
        Introduced a metrics layer so active customer means the same thing in every {product} report.
        Reduced BigQuery spend by 45 percent through partitioning and by deleting queries nobody opened.
        Shipped a demand forecast that lowered weekly stock-outs for the {product} business by roughly a fifth.
        Put model training on a schedule with MLflow tracking, replacing a notebook on one person's laptop.
        Worked with legal to mask national ID numbers and phone fields across the warehouse.
        Coached two analysts from spreadsheet exports to version controlled SQL.
        Detected a silent time zone shift in card events by comparing daily totals with the bank file.
        Wrote the on-call notes that let any engineer restart a failed {product} load at 6 a.m.
    """),
    "junior": lines("""
        Built 9 dashboards in Metabase for the {product} operations team.
        Cleaned customer addresses from three sources and merged duplicates with simple matching rules.
        Automated a weekly {product} report that used to take a colleague half a day.
        Wrote SQL checks for missing and negative amounts and sent the failures to a Slack channel.
        Labelled and prepared 8,000 support tickets for a classification experiment.
        Compared two forecasting methods for {product} volume and wrote up why the simpler one won.
        Moved ad hoc scripts into a repository with a README and a requirements file.
        Helped migrate 30 Excel based {product} reports into one data model.
        Ran A/B test analysis on signup copy and learned how long to wait before believing it.
        Documented column meanings for the 20 tables analysts ask about most.
        Scheduled the {product} exchange rate import with Airflow and added retries.
        Fixed a join that had been double counting refunded orders for two months.
    """),
    "projects": [
        ("cairo air", "Collects public air quality readings daily and charts them by district."),
        ("dbt-football", "Modelled Egyptian league match data to practise slowly changing dimensions."),
        ("arabic-review-sentiment", "A baseline classifier for Arabic product reviews with an honest error analysis."),
        ("metro crowding", "Estimated busy hours on Line 3 from a small manual survey."),
        ("receipt parser", "Extracts totals from photographed receipts and reports how often it is wrong."),
        ("price tracker", "Tracks supermarket prices weekly to see inflation on a personal shopping list."),
    ],
    "grad": lines("""
        Predicting student dropout risk from anonymised attendance and grade records.
        Crop disease detection from leaf photos, trained on a public dataset and a few hundred of our own.
        A traffic forecasting model for the Ring Road using speed samples collected over a semester.
        Arabic handwriting recognition for bank cheque amounts.
        A recommendation system for the university library catalogue.
    """),
    "certs": ["dbt Analytics Engineering", "Google Data Analytics", "DeepLearning.AI Machine Learning Specialization", "Databricks Lakehouse Fundamentals", "Microsoft Power BI Data Analyst"],
    "repos": [
        ("revenue-models", "dbt project for daily revenue", "Python"),
        ("airflow-fx-rates", "Exchange rate loads with retries", "Python"),
        ("cairo-air", "Air quality collection and charts", "Jupyter Notebook"),
        ("arabic-sentiment", "Review classifier baseline", "Jupyter Notebook"),
        ("dbt-football", "League data models", "PLpgSQL"),
        ("receipt-parser", "Totals from receipt photos", "Python"),
        ("price-tracker", "Weekly supermarket prices", "R"),
    ],
    "live": [
        ("How would you know a daily table is wrong before someone complains?",
         "If the job is green then the data is correct.",
         "I would check the row count against yesterday and look for nulls.",
         "I would test freshness, volume, uniqueness and totals against a source of truth, and block publishing when one of them fails."),
        ("A model's accuracy dropped this month. What do you do?",
         "Train it again with more layers.",
         "I would check whether the input data changed and retrain on recent data.",
         "I would compare input distributions and label quality first, check for a pipeline change upstream, and only then retrain with a held out recent month."),
        ("Explain what a median is to someone in marketing.",
         "It is like the average, more or less.",
         "It is the middle value when you sort everyone.",
         "Line up all customers by spend and take the one in the middle; a few very big buyers move the average but hardly move that person."),
        ("Two teams want different definitions of an active user. What happens?",
         "I would give each team its own number.",
         "I would arrange a meeting and let them agree.",
         "I would show both numbers side by side with what each includes, agree one name per definition, and write it in the model."),
    ],
    "wrong": lines("""
        The bank file is usually wrong, our database is the source of truth.
        I would just add the missing amount manually to the dashboard.
        Time zones do not matter for daily totals.
        More data always fixes a model, whatever the data is.
        If the SQL runs without errors the numbers are right.
    """),
    "good_files": {
        "models/marts/daily_revenue.sql": '''-- one row per cairo calendar day; safe to rebuild any single day
{{ config(materialized="incremental", unique_key="revenue_date", incremental_strategy="delete+insert") }}

with captured as (
    select
        (captured_at at time zone 'Africa/Cairo')::date as revenue_date,
        payment_id,
        amount_egp
    from {{ ref("stg_payments") }}
    where status = 'captured'
    {% if is_incremental() %}
      and captured_at >= now() - interval '3 days'
    {% endif %}
)

select revenue_date, count(distinct payment_id) as payments, sum(amount_egp) as revenue_egp
from captured
group by 1
''',
        "tests/assert_revenue_matches_bank.sql": '''select r.revenue_date, r.revenue_egp, b.total_egp
from {{ ref("daily_revenue") }} r
join {{ ref("stg_bank_totals") }} b using (revenue_date)
where abs(r.revenue_egp - b.total_egp) > 1
''',
    },
    "bad_files": {
        "analysis_final2.py": '''import pandas as pd

df = pd.read_excel("C:/Users/me/Desktop/data new (1).xlsx")
df = df.dropna()
total = 0
for i in range(len(df)):
    total = total + df.iloc[i]["amount"]
print(total)

df2 = pd.read_excel("C:/Users/me/Desktop/data new (1).xlsx")
df2 = df2.dropna()
total2 = 0
for i in range(len(df2)):
    total2 = total2 + df2.iloc[i]["amount"]
print(total2)
# TODO why different from finance??
''',
    },
}
