import os
from datetime import timedelta
from flask import Flask, jsonify
from flask_cors import CORS
from flask_jwt_extended import JWTManager
from pymongo.errors import PyMongoError, DuplicateKeyError
from werkzeug.exceptions import HTTPException
from .store import connect, indexes, database, oid


def create_app(db=None):
    from . import auth, interview, admin

    app = Flask(__name__)
    key = os.getenv("JWT_SECRET", "")
    if len(key) < 32:
        raise RuntimeError("Configure a random JWT_SECRET of at least 32 characters.")
    app.config.update(
        JWT_SECRET_KEY=key,
        JWT_ACCESS_TOKEN_EXPIRES=timedelta(hours=8),
        MAX_CONTENT_LENGTH=9 * 1024 * 1024,
    )
    CORS(
        app,
        resources={
            r"/api/*": {
                "origins": [os.getenv("FRONTEND_ORIGIN", "http://localhost:5173")]
            }
        },
    )
    jwt = JWTManager(app)
    app.extensions["database"] = connect() if db is None else db
    indexes(app.extensions["database"])

    @jwt.token_in_blocklist_loader
    def blocked(header, token):
        user = database().users.find_one({"_id": oid(token["sub"])}, {"epoch": 1})
        return (
            not user
            or user.get("epoch", 0) != token.get("epoch", 0)
            or bool(database().revoked.find_one({"_id": token["jti"]}))
        )

    for blueprint in (auth.auth, auth.student, interview.bp, admin.bp):
        app.register_blueprint(blueprint)

    @app.errorhandler(HTTPException)
    def http_error(e):
        return jsonify(error=e.description), e.code

    @app.errorhandler(DuplicateKeyError)
    def duplicate(e):
        return jsonify(error="Record already exists. Refresh and try again."), 409

    @app.errorhandler(PyMongoError)
    def db_error(e):
        return jsonify(error="Database unavailable. Retry after service recovery."), 503

    @app.after_request
    def private(response):
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    return app
