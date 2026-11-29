import {useRef, useState} from 'react';
import type {FormEvent} from 'react';
import type {RentalForReturn, ReturnInput, ReturnProblem, ReturnProblemType} from './returnApi';

type ProblemDraft = {key: number; type: ReturnProblemType; description: string; component: string; quantity: string};

export function ReturnInspectionForm({rental, disabled, onConfirm}: {
  rental: RentalForReturn;
  disabled: boolean;
  onConfirm: (input: ReturnInput) => void;
}) {
  const [condition, setCondition] = useState('');
  const [completeness, setCompleteness] = useState('');
  const [comment, setComment] = useState('');
  const [rows, setRows] = useState<ProblemDraft[]>([]);
  const [error, setError] = useState('');
  const [review, setReview] = useState<ReturnInput | null>(null);
  const nextKey = useRef(0);

  function addProblem(type: ReturnProblemType) {
    setRows(current => [...current, {key: ++nextKey.current, type, description: '', component: '', quantity: ''}]);
  }

  function updateProblem(key: number, values: Partial<ProblemDraft>) {
    setRows(current => current.map(row => row.key === key ? {...row, ...values} : row));
  }

  function prepare(event: FormEvent) {
    event.preventDefault();
    setError('');
    if (!condition || !completeness) {
      setError('Укажите состояние вещи и полноту комплекта.');
      return;
    }
    const selected = rows.filter(row => row.type === 'missing_component' ? completeness === 'missing' : condition === 'problem');
    if (condition === 'problem' && !selected.some(row => row.type !== 'missing_component')) {
      setError('Добавьте и опишите хотя бы одну проблему состояния.');
      return;
    }
    if (completeness === 'missing' && !selected.some(row => row.type === 'missing_component')) {
      setError('Укажите недостающую комплектующую и количество.');
      return;
    }
    const problems: ReturnProblem[] = [];
    const totals = new Map<number, number>();
    for (const row of selected) {
      if (!row.description.trim()) {
        setError('Заполните описание каждой проблемы.');
        return;
      }
      const problem: ReturnProblem = {problem_type: row.type, description: row.description.trim()};
      if (row.type === 'missing_component') {
        const component = rental.components.find(item => String(item.id) === row.component);
        const quantity = Number(row.quantity);
        if (!component || !/^\d+$/.test(row.quantity) || !Number.isSafeInteger(quantity) || quantity <= 0) {
          setError('Выберите комплектующую из списка и укажите целое положительное количество.');
          return;
        }
        const total = (totals.get(component.id) ?? 0) + quantity;
        if (total > component.quantity) {
          setError(`Недостача «${component.name}» превышает количество в комплекте (${component.quantity}).`);
          return;
        }
        totals.set(component.id, total);
        problem.product_component_id = component.id;
        problem.missing_quantity = quantity;
      }
      problems.push(problem);
    }
    setReview({condition_ok: condition === 'ok', completeness_ok: completeness === 'complete', comment: comment || null, problems});
  }

  return <section className="employee-panel return-inspection">
    <h2>{review ? 'Проверьте данные перед возвратом' : 'Возвратный осмотр'}</h2>
    <p>После подтверждения осмотр и возврат сохраняются вместе. Сохранённый осмотр изменить нельзя.</p>
    {error && <p className="feedback error" role="alert">{error}</p>}
    {review ? <>
      <dl className="return-review"><dt>Состояние</dt><dd>{review.condition_ok ? 'Исправно' : 'Есть проблемы'}</dd>
        <dt>Комплектность</dt><dd>{review.completeness_ok ? 'Полный комплект' : 'Есть недостача'}</dd>
        <dt>Комментарий</dt><dd>{review.comment || 'Без комментария'}</dd></dl>
      <ul>{review.problems.map((problem, index) => <li key={index}>
        {problem.description}{problem.problem_type === 'missing_component'
          && ` — ${rental.components.find(item => item.id === problem.product_component_id)?.name}, ${problem.missing_quantity} шт.`}
      </li>)}</ul>
      <div className="return-actions"><button type="button" disabled={disabled} onClick={() => setReview(null)}>Исправить до подтверждения</button>
        <button type="button" disabled={disabled} onClick={() => onConfirm(review)}>Подтвердить возврат</button></div>
    </> : <form onSubmit={prepare} noValidate>
      <fieldset disabled={disabled}>
        <fieldset>
        <legend>Состояние вещи</legend>
        <label className="employee-check"><input type="radio" name="return-condition" checked={condition === 'ok'} onChange={() => setCondition('ok')}/>Исправно</label>
        <label className="employee-check"><input type="radio" name="return-condition" checked={condition === 'problem'} onChange={() => setCondition('problem')}/>Есть повреждение или неисправность</label>
        </fieldset><fieldset>
        <legend>Полнота комплекта</legend>
        <label className="employee-check"><input type="radio" name="return-completeness" checked={completeness === 'complete'} onChange={() => setCompleteness('complete')}/>Полный комплект</label>
        <label className="employee-check"><input type="radio" name="return-completeness" checked={completeness === 'missing'} onChange={() => setCompleteness('missing')}/>Есть недостача</label>
        </fieldset>
        {condition === 'problem' && <button type="button" onClick={() => addProblem('damage')}>Добавить проблему состояния</button>}
        {completeness === 'missing' && <>
          {rental.components.length === 0 ? <p role="alert">В данных товара нет комплектующих. Недостачу нельзя записать без их списка.</p>
            : <button type="button" onClick={() => addProblem('missing_component')}>Добавить недостающую комплектующую</button>}
        </>}
        {rows.filter(row => row.type === 'missing_component' ? completeness === 'missing' : condition === 'problem').map((row, index) => <fieldset className="return-problem" key={row.key}>
          <legend>Проблема {index + 1}</legend>
          {row.type === 'missing_component' ? <>
            <label htmlFor={`return-component-${row.key}`}>Комплектующая</label><select id={`return-component-${row.key}`} value={row.component} onChange={event => updateProblem(row.key, {component: event.target.value})}>
              <option value="">Выберите комплектующую</option>{rental.components.map(component => <option key={component.id} value={component.id}>{component.name} — в комплекте {component.quantity} шт.</option>)}
            </select>
            <label>Недостающее количество<input type="number" min="1" step="1" value={row.quantity} onChange={event => updateProblem(row.key, {quantity: event.target.value})}/></label>
          </> : <label>Вид проблемы<select value={row.type} onChange={event => updateProblem(row.key, {type: event.target.value as ReturnProblemType})}>
            <option value="damage">Повреждение</option><option value="malfunction">Неисправность</option><option value="other">Другая проблема состояния</option>
          </select></label>}
          <label>Описание проблемы<textarea value={row.description} onChange={event => updateProblem(row.key, {description: event.target.value})}/></label>
          <button type="button" className="return-remove" onClick={() => setRows(current => current.filter(item => item.key !== row.key))}>Убрать проблему</button>
        </fieldset>)}
        <label>Комментарий к возврату<textarea value={comment} onChange={event => setComment(event.target.value)}/></label>
        <button type="submit">Проверить введённое</button>
      </fieldset>
    </form>}
  </section>;
}
