"""Run local baselines and compute an optimistic bound on classifier overhead."""
from measure import study,metrics,predict,prompt,ENC
import json


def baselines():
    data,rows = study()
    predictions = dict(always=[1]*24,never=[0]*24,
                       fixed=[r['pair'][0] for r in rows],semantic=[r['pair'][1] for r in rows],
                       adaptive=predict(rows,range(4)),oracle=[r['label'] for r in rows])
    groups = [prompt([row[2] for row in data[i:i+6]]) for i in range(0,len(data),6)]
    standalone = sum(len(ENC.encode(msg)) for msg in groups)
    costs = {k:metrics(rows,guesses) for k,guesses in predictions.items()}
    saving = costs['always']['note_tokens']-costs['oracle']['note_tokens']
    return dict(metrics=costs,standalone_inputs=standalone,
                best_saving_with_full_recall=saving,
                break_even_length_factor_excluding_output=standalone/saving)


if __name__=='__main__':
    print(json.dumps(baselines(),indent=2))
