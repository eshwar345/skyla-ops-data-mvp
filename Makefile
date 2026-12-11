install:
	python -m pip install -r requirements.txt

pipeline:
	python -m src.generate_raw
	python -m src.elt
	python -m src.alerts

run: pipeline
	python -m streamlit run app.py

verify:
	python -m src.generate_raw
	python -m src.elt
	python -m src.alerts
	python -c "import duckdb; c=duckdb.connect('data/skyla.duckdb', read_only=True); [print(t, c.execute(f'select count(*) from {t}').fetchone()[0]) for t in ['mart_daily_property','mart_fnb_weekly','dq_results','mart_pace_alerts','metric_dictionary']]"
