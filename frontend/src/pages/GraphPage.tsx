import { useEffect, useState } from 'react'
import { Link } from 'react-router'
import { ApiError, request } from '../api/client'
import './graph.css'

interface CatalogNode {
  id: number
  name: string
  abstraction: string
  status: string
  topics: { slug: string; title: string }[]
}

interface Relation {
  source_id: number
  target_id: number
  nature: string
  view_id: number
}

interface Neighborhood {
  center: number
  target: number | null
  nodes: number[]
  edges: Relation[]
  neighbors_total: number
  path: number[] | null
  distance: number | null
}

function message(error: unknown) {
  return error instanceof ApiError
    ? error.message
    : 'Не удалось получить данные графа.'
}

function pairKey(a: number, b: number) {
  return `${Math.min(a, b)}:${Math.max(a, b)}`
}

function GraphDiagram({ graph, catalog, onOpen }: {
  graph: Neighborhood
  catalog: Map<number, CatalogNode>
  onOpen: (id: number) => void
}) {
  const neighbors = graph.nodes.slice(1)
  const positions = new Map<number, { x: number; y: number }>()

  positions.set(graph.center, {
    x: 400,
    y: 255,
  })

  neighbors.forEach((id, i) => {
    const angle =
      2 * Math.PI * i / neighbors.length - Math.PI / 2

    positions.set(id, {
      x: 400 + 310 * Math.cos(angle),
      y: 255 + 190 * Math.sin(angle),
    })
  })

  const unique = new Map<string, Relation>()

  for (const edge of graph.edges) {
    unique.set(
      pairKey(edge.source_id, edge.target_id),
      edge,
    )
  }

  const path = graph.path ?? []

  const pathEdges = new Set(
    path.slice(1).map(
      (id, i) => pairKey(path[i], id),
    ),
  )

  return (
    <div className="graph-scroll">
      <svg
        viewBox="0 0 800 510"
        className="cwe-graph"
        role="group"
        aria-label="Интерактивный граф ближайших связей CWE"
      >
        {[...unique.entries()].map(([key, edge]) => {
          const a = positions.get(edge.source_id)
          const b = positions.get(edge.target_id)

          if (!a || !b) return null

          return (
            <line
              key={key}
              x1={a.x}
              y1={a.y}
              x2={b.x}
              y2={b.y}
              className={
                pathEdges.has(key)
                  ? 'graph-edge highlighted'
                  : 'graph-edge'
              }
            />
          )
        })}

        {graph.nodes.map(id => {
          const position = positions.get(id)

          if (!position) return null

          const current = id === graph.center
          const selected = current || path.includes(id)
          const node = catalog.get(id)

          return (
            <g
              key={id}
              transform={`translate(${position.x} ${position.y})`}
              role="button"
              tabIndex={0}
              aria-label={`Открыть CWE-${id}: ${node?.name ?? ''}`}
              className={`graph-node${selected ? ' highlighted' : ''}`}
              onClick={() => onOpen(id)}
              onKeyDown={event => {
                if (
                  event.key === 'Enter' ||
                  event.key === ' '
                ) {
                  event.preventDefault()
                  onOpen(id)
                }
              }}
            >
              <title>
                {node?.name ?? `CWE-${id}`}
              </title>

              <circle r={current ? 38 : 32} />

              <text
                textAnchor="middle"
                dominantBaseline="central"
              >
                CWE-{id}
              </text>
            </g>
          )
        })}
      </svg>
    </div>
  )
}

export default function GraphPage() {
  const [catalog, setCatalog] =
    useState<CatalogNode[] | null>(null)

  const [graph, setGraph] =
    useState<Neighborhood | null>(null)

  const [center, setCenter] = useState(89)

  const [target, setTarget] =
    useState<number | null>(null)

  const [search, setSearch] = useState('')
  const [catalogError, setCatalogError] = useState('')
  const [graphError, setGraphError] = useState('')
  const [reload, setReload] = useState(0)

  useEffect(() => {
    const controller = new AbortController()

    request<CatalogNode[]>('/graph/nodes', {
      signal: controller.signal,
    })
      .then(data => {
        if (!controller.signal.aborted) {
          setCatalog(data)
        }
      })
      .catch((error: unknown) => {
        if (!controller.signal.aborted) {
          setCatalogError(message(error))
        }
      })

    return () => controller.abort()
  }, [reload])

  useEffect(() => {
    const controller = new AbortController()

    const query = `center=${center}${
      target === null ? '' : `&target=${target}`
    }`

    request<Neighborhood>(
      `/graph/neighborhood?${query}`,
      {
        signal: controller.signal,
      },
    )
      .then(data => {
        if (!controller.signal.aborted) {
          setGraph(data)
        }
      })
      .catch((error: unknown) => {
        if (!controller.signal.aborted) {
          setGraphError(message(error))
        }
      })

    return () => controller.abort()
  }, [center, target, reload])

  function choose(
    nextCenter: number,
    nextTarget: number | null,
  ) {
    if (
      nextCenter === center &&
      nextTarget === target
    ) return

    setGraph(null)
    setGraphError('')
    setCenter(nextCenter)
    setTarget(nextTarget)
  }

  function retry() {
    setCatalog(null)
    setGraph(null)
    setCatalogError('')
    setGraphError('')
    setReload(n => n + 1)
  }

  const byId = new Map(
    (catalog ?? []).map(
      node => [node.id, node],
    ),
  )

  const selected = byId.get(center)
  const query = search.trim().toLowerCase()

  const results = (catalog ?? []).filter(node => {
    if (!query) return node.topics.length > 0

    return `CWE-${node.id} ${node.name} ${node.topics.map(t => t.title).join(' ')}`
      .toLowerCase()
      .includes(query)
  })

  const visible =
    graph?.center === center &&
    graph?.target === target
      ? graph
      : null

  return (
    <div className="graph-page">
      <header className="page-heading">
        <span className="eyebrow">
          Открытые данные
        </span>

        <h1>Граф CWE</h1>

        <p className="muted">
          Изучайте связи между программными недостатками.
        </p>
      </header>

      {(catalogError || graphError) && (
        <section className="panel graph-panel">
          <p className="error" role="alert">
            {catalogError || graphError}
          </p>

          <button
            className="primary-button"
            onClick={retry}
          >
            Повторить
          </button>
        </section>
      )}

      <section className="panel graph-panel">
        <label className="graph-search">
          Найти недостаток

          <input
            type="search"
            value={search}
            onChange={event => setSearch(event.target.value)}
            placeholder="CWE-89, SQL, контроль доступа"
          />
        </label>

        <p className="muted">
          {!catalog
            ? 'Загрузка каталога...'
            : query
              ? `Найдено: ${results.length}. Показано: ${Math.min(12, results.length)}.`
              : 'Без поискового запроса показаны учебные темы.'}
        </p>

        <div className="graph-results">
          {results.slice(0, 12).map(node => (
            <div className="graph-result" key={node.id}>
              <span>
                <strong>CWE-{node.id}</strong>
                {' · '}
                {node.topics[0]?.title ?? node.name}
              </span>

              <div className="graph-actions">
                <button
                  className="graph-button"
                  aria-pressed={center === node.id}
                  onClick={() => choose(node.id, target)}
                >
                  Центр
                </button>

                <button
                  className="graph-button"
                  aria-pressed={target === node.id}
                  onClick={() => choose(center, node.id)}
                >
                  Цель
                </button>
              </div>
            </div>
          ))}
        </div>

        {catalog && results.length === 0 && (
          <p className="muted">
            Ничего не найдено.
          </p>
        )}
      </section>

      <section className="panel graph-panel">
        <h2>CWE-{center}</h2>

        {selected && (
          <>
            <p>{selected.name}</p>

            <p className="muted">
              Уровень: {selected.abstraction}
              {' · '}
              Статус: {selected.status}
            </p>

            {selected.topics.map(topic => (
              <p key={topic.slug}>
                <Link to={`/learning/${topic.slug}`}>
                  К уроку: {topic.title}
                </Link>
              </p>
            ))}
          </>
        )}

        {visible && catalog ? (
          <>
            <p className="muted">
              Соседей: {visible.neighbors_total}.
              Показано: {visible.nodes.length - 1}.
            </p>

            <GraphDiagram
              graph={visible}
              catalog={byId}
              onOpen={id => choose(id, target)}
            />

            <p className="muted">
              Нажмите на вершину, чтобы сделать её центром.
              Для навигации связи считаются двусторонними.
            </p>
          </>
        ) : !graphError && !catalogError && (
          <p role="status" className="muted">
            Загрузка графа...
          </p>
        )}
      </section>

      <section className="panel graph-panel">
        <h2>Кратчайший путь (BFS)</h2>

        <p className="muted">
          Начало: CWE-{center} · Цель: {
            target === null
              ? 'не выбрана'
              : `CWE-${target}`
          }
        </p>

        {target !== null && (
          <button
            className="graph-button"
            onClick={() => choose(center, null)}
          >
            Сбросить цель
          </button>
        )}

        {target === null ? (
          <p className="muted">
            Найдите второй недостаток и нажмите «Цель».
          </p>
        ) : visible ? (
          visible.path ? (
            <>
              <p>
                Длина кратчайшего пути: {' '}
                <strong>{visible.distance}</strong>
              </p>

              <div className="graph-path">
                {visible.path.map((id, i) => (
                  <div key={id}>
                    {i > 0 && (
                      <span aria-hidden="true"> → </span>
                    )}

                    <button
                      className="graph-button"
                      title={byId.get(id)?.name}
                      onClick={() => choose(id, target)}
                    >
                      CWE-{id}
                    </button>
                  </div>
                ))}
              </div>
            </>
          ) : (
            <p className="muted">
              Между вершинами нет пути
              в импортированном графе.
            </p>
          )
        ) : !graphError && (
          <p role="status" className="muted">
            Поиск пути...
          </p>
        )}

        <p className="muted">
          Путь обозначает близость в классификации CWE,
          а не последовательность атак.
        </p>
      </section>

      {visible && (
        <section className="panel graph-panel">
          <h2>Исходные отношения MITRE</h2>

          <p className="muted">
            Связи между отображаемыми вершинами
            с оригинальными направлениями
            и идентификаторами представлений.
          </p>

          {visible.edges.length === 0 ? (
            <p className="muted">
              Отношения отсутствуют.
            </p>
          ) : (
            <div className="graph-scroll">
              <table className="graph-table">
                <thead>
                  <tr>
                    <th>Источник</th>
                    <th>Цель</th>
                    <th>Nature</th>
                    <th>View ID</th>
                  </tr>
                </thead>

                <tbody>
                  {visible.edges.map(edge => (
                    <tr
                      key={`${edge.source_id}:${edge.target_id}:${edge.nature}:${edge.view_id}`}
                    >
                      <td>CWE-{edge.source_id}</td>
                      <td>CWE-{edge.target_id}</td>
                      <td>{edge.nature}</td>
                      <td>{edge.view_id}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          <a
            href="https://cwe.mitre.org/"
            target="_blank"
            rel="noreferrer"
          >
            Каталог MITRE CWE
          </a>
        </section>
      )}
    </div>
  )
}