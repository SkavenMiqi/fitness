"""Reuse the existing SDL2/Python dependency distribution, not TalkApp's app payload."""
import json
import sys

path = sys.argv[1]
with open(path, encoding='utf-8') as stream:
    data = json.load(stream)
data['dist_name'] = 'fitnessapp'
with open(path, 'w', encoding='utf-8') as stream:
    json.dump(data, stream)
