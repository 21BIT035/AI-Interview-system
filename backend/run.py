from dotenv import load_dotenv
from waitress import serve
from app import create_app
from app.worker import start_workers
from pymongo.errors import PyMongoError

if __name__ == "__main__":
    load_dotenv()
    try:
        app = create_app()
    except PyMongoError:
        raise SystemExit(
            "Cannot reach MongoDB. Start the service and verify MONGO_URI and database permissions."
        )
    start_workers(app)
    print("Interview API listening at http://127.0.0.1:5000", flush=True)
    serve(app, host="127.0.0.1", port=5000, threads=8)
