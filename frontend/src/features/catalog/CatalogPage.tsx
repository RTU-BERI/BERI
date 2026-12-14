import {useEffect, useState} from 'react';
import type {FormEvent} from 'react';
import {getCategories, getProducts} from './api';
import {ProductCard} from './ProductCard';
import type {Category, Product} from './types';
import './catalog.css';

export function CatalogPage() {
  const [categories, setCategories] = useState<Category[]>([]);
  const [products, setProducts] = useState<Product[]>([]);
  const [draftSearch, setDraftSearch] = useState('');
  const [search, setSearch] = useState('');
  const [category, setCategory] = useState('');
  const [retry, setRetry] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError(false);
    Promise.all([getCategories(), getProducts(search, category)]).then(([nextCategories, nextProducts]) => {
      if (active) {
        setCategories(nextCategories);
        setProducts(nextProducts);
      }
    }).catch(() => {if (active) setError(true);})
      .finally(() => {if (active) setLoading(false);});
    return () => {active = false;};
  }, [search, category, retry]);

  function submit(event: FormEvent) {
    event.preventDefault(); setSearch(draftSearch.trim());
  }

  function reset() {
    setDraftSearch(''); setSearch(''); setCategory('');
  }

  const categoryNames = new Map(categories.map(item => [item.id, item.name]));

  return <main className="catalog-page">
    <div className="catalog-heading"><p className="eyebrow">ВЕЩИ ДЛЯ ВАШИХ ПЛАНОВ</p><h1>Каталог товаров</h1><p>Найдите то, что нужно для дома, дела и отдыха.</p></div>
    <form className="catalog-filters" onSubmit={submit} aria-label="Поиск и фильтры">
      <label className="search-field">Название товара<input type="search" value={draftSearch} onChange={event => setDraftSearch(event.target.value)} placeholder="Что вы ищете?"/></label>
      <div className="category-field"><label htmlFor="catalog-category">Категория</label><select id="catalog-category" value={category} disabled={categories.length === 0 && (loading || error)} onChange={event => setCategory(event.target.value)}>
        <option value="">Все категории</option>{categories.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
      </select></div>
      <button type="submit">Найти</button><button className="secondary-button" type="button" onClick={reset}>Сбросить</button>
    </form>
    <section className="catalog-results" aria-label="Товары" aria-busy={loading}>
      {error ? <div className="catalog-state error" role="alert"><h2>Не удалось загрузить каталог</h2><p>Проверьте соединение и попробуйте снова.</p><button type="button" onClick={() => setRetry(value => value + 1)}>Повторить запрос</button></div>
        : loading ? <div className="catalog-state" role="status">Загрузка…</div>
        : products.length === 0 ? <div className="catalog-state" role="status"><h2>Товары не найдены</h2><p>Попробуйте другое название или сбросьте поиск и категорию.</p></div>
        : <><p className="results-count" role="status">Найдено товаров: {products.length}</p><div className="product-grid">{products.map(product => <ProductCard key={product.id} product={product} categoryName={categoryNames.get(product.category) ?? 'Категория не указана'}/>)}</div></>}
    </section>
  </main>;
}
