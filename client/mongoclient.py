from pymongo import MongoClient

client = MongoClient('mongodb://localhost:27017/')
db = client['image_db']
collection = db['images']

def get_collection():
    return collection