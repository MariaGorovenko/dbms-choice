"""Run: python -m app.ranking_explanation_demo [--live]"""
import json
import sys
from app.ranking import Candidate
from app.requirement_drafts import new_draft, set_answer
from app.requirements_ranking import Decision, evaluate_confirmed_draft
from app.ranking_explanation import explain_ranking


class DemoClient:
    def chat_json(self, messages):
        facts = json.loads(messages[1]['content'])['trusted_facts']
        return {'summary': 'Сравнение выполнено только по подтверждённым критериям.',
                'contextual_recommendation': 'Перед выбором следует уточнить характер нагрузки.',
                'suggested_criteria': ['Требования к транзакциям'],
                'notes': [{'key': c['key'],
                           'text': 'Обязательное требование выполнено.' if c['eligible'] else 'Обязательное требование не выполнено.',
                           'contextual_analysis': 'Демонстрационный анализ требует проверки применимости.',
                           'advantages': ['Следует изучить возможности продукта'],
                           'limitations': ['Нагрузка пока не определена'],
                           'recommended_role': 'Кандидат для дальнейшей проверки' if c['eligible'] else 'Не подходит при текущих условиях',
                           'additional_checks': ['Уточнить характер нагрузки']}
                          for c in facts['candidates']]}



def main():
    draft = set_answer(new_draft(description='Интернет-магазин: нужна поддержка SQL и надёжное сохранение заказов'),
                       'sql_queries', status='confirmed', value=True, source='user')
    catalog = {'sql_queries': {'value_type': 'boolean', 'direction': 'MAX', 'is_active': True}}
    candidates = [Candidate('PostgreSQL', {'sql_queries': True}),
                  Candidate('MySQL', {'sql_queries': True}),
                  Candidate('ClickHouse', {'sql_queries': True}),
                  Candidate('SQLite', {'sql_queries': True}),
                  Candidate('MongoDB', {'sql_queries': False})]
    result = evaluate_confirmed_draft(draft, catalog, {'sql_queries': Decision(1, True)}, candidates)
    if '--live' in sys.argv:
        from app.llm_client import LLMClient
        client = LLMClient()
    else:
        client = DemoClient()
    report = explain_ranking(result, draft['description'], client, fallback=True)
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
