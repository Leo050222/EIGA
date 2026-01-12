from datetime import datetime

from pymongo import MongoClient


def main():
    uri = "mongodb://localhost:27017/"
    db_name = "tc"
    collection_name = "images"

    client = MongoClient(uri)
    col = client[db_name][collection_name]

    count = col.count_documents({})
    print(f"[{datetime.now().isoformat(timespec='seconds')}] {db_name}.{collection_name} docs={count}")

    result = col.delete_many({})
    print(f"Deleted: {result.deleted_count}")


if __name__ == "__main__":
    main()