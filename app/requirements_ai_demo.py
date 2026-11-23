"""Usage: python -m app.requirements_ai_demo [--live]. No database writes."""
import argparse
import json
from app.extended_criteria import NEW_CRITERIA
from app.requirement_drafts import new_draft
from app.requirements_ai import analyze_draft
from app.llm_client import LLMClient, LLMError

class ExampleClient:
    def chat_json(self, messages):
        return {'suggestions': [{'code':'acid_transactions','value':True,
                                  'evidence':'Нужно сохранять заказы атомарно'}],
                'context':[], 'questions':[{'code':'peak_users',
                'text':'Сколько покупателей будут пользоваться системой одновременно в часы пик?'}]}

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--live',action='store_true',help='Use real configured GigaChat')
    args=parser.parse_args()
    draft=new_draft(description='Интернет-магазин. Нужно сохранять заказы атомарно. Нагрузка пока неизвестна.')
    catalog={s.code:{'name':s.name,'value_type':s.value_type,'question':s.question,'example':s.example} for s in NEW_CRITERIA}
    try:
        updated,report=analyze_draft(draft,catalog,LLMClient() if args.live else ExampleClient())
        print(json.dumps({'answers':updated['answers'],'questions':updated['questions'],
                          'ignored':report['ignored']},ensure_ascii=False,indent=2))
    except (LLMError,ValueError) as exc:
        print('Анализ не выполнен:',str(exc))
        raise SystemExit(1)

if __name__=='__main__': main()
