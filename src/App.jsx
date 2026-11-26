import {useEffect, useMemo, useState} from 'react';
import {
  HStack,
  Layout,
  LayoutContent,
  LayoutHeader,
  StackItem,
  VStack,
} from '@astryxdesign/core/Layout';
import {Heading, Text} from '@astryxdesign/core/Text';
import {TextInput} from '@astryxdesign/core/TextInput';
import {Button} from '@astryxdesign/core/Button';
import {Banner} from '@astryxdesign/core/Banner';
import {Badge} from '@astryxdesign/core/Badge';
import {EmptyState} from '@astryxdesign/core/EmptyState';
import {Table, proportional, useTableSortable} from '@astryxdesign/core/Table';
import {useAnnounce} from '@astryxdesign/core/hooks';
import dataUrl from '../data/records.enc?url';
import {decryptRecords} from './decrypt.js';
import {
  formatDate,
  hasExactName,
  parseCSV,
  searchRecords,
} from './csv.js';

const columns = [
  {
    key: 'name',
    sortable: true,
    header: 'Name',
    width: proportional(2),
    renderCell: record => <Text weight="semibold">{record.name}</Text>,
  },
  {
    key: 'address',
    sortable: true,
    header: 'Address',
    width: proportional(3),
    renderCell: record => <Text>{record.address || '—'}</Text>,
  },
  {
    key: 'county',
    sortable: true,
    header: 'County',
    width: proportional(1),
  },
  {
    key: 'invoice_number',
    sortable: true,
    header: 'Invoice',
    width: proportional(1),
    renderCell: record => (
      <Text type="code" hasTabularNumbers>
        {record.invoice_number || '—'}
      </Text>
    ),
  },
  {
    key: 'date',
    sortable: true,
    header: 'Date',
    width: proportional(1),
    renderCell: record => (
      <Text hasTabularNumbers>{formatDate(record.date)}</Text>
    ),
  },
];

// Dates sort by calendar, invoice numbers by year then number; blanks go last.
function sortKey(record, key) {
  const value = record[key] || '';
  if (key === 'date') {
    const [m, d, y] = value.split('/').map(Number);
    return y ? y * 10000 + m * 100 + d : null;
  }
  if (key === 'invoice_number') {
    const match = value.match(/^(\d{4})-(\d+)/);
    return match ? Number(match[1]) * 100000 + Number(match[2]) : null;
  }
  return value.trim() ? value.toLocaleLowerCase() : null;
}

function sortRecords(records, sort) {
  if (!sort.length) return records;
  const [{sortKey: key, direction}] = sort;
  const sign = direction === 'ascending' ? 1 : -1;
  return [...records].sort((a, b) => {
    const x = sortKey(a, key);
    const y = sortKey(b, key);
    if (x === null || y === null) return (x === null) - (y === null);
    return (x < y ? -1 : x > y ? 1 : 0) * sign;
  });
}

export function App() {
  const initialQuery = new URLSearchParams(window.location.search).get('q') || '';
  const [records, setRecords] = useState([]);
  const [inputValue, setInputValue] = useState(initialQuery);
  const [query, setQuery] = useState(initialQuery.trim());
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState('');
  const [envelope, setEnvelope] = useState(null);
  const [isUnlocked, setIsUnlocked] = useState(false);
  const [password, setPassword] = useState('');
  const [isUnlocking, setIsUnlocking] = useState(false);
  const [unlockError, setUnlockError] = useState('');
  const [sort, setSort] = useState([]);
  const sortable = useTableSortable({
    sort,
    onSortChange: setSort,
    allowUnsortedState: true,
  });
  const announce = useAnnounce();

  useEffect(() => {
    async function loadEnvelope() {
      try {
        const response = await fetch(dataUrl);
        if (!response.ok) throw new Error(`Data request failed: ${response.status}`);
        setEnvelope(await response.json());
      } catch (loadError) {
        console.error(loadError);
        setError('The title record file could not be loaded.');
      } finally {
        setIsLoading(false);
      }
    }

    loadEnvelope();
  }, []);

  async function unlock() {
    if (!password || !envelope) return;
    setIsUnlocking(true);
    setUnlockError('');
    try {
      setRecords(parseCSV(await decryptRecords(envelope, password)));
      setIsUnlocked(true);
      setPassword('');
    } catch {
      setUnlockError('That password did not unlock the records.');
    } finally {
      setIsUnlocking(false);
    }
  }

  const matches = useMemo(
    () => searchRecords(records, query),
    [records, query],
  );
  const sortedMatches = useMemo(() => sortRecords(matches, sort), [matches, sort]);
  const exactMatch = useMemo(
    () => hasExactName(records, query),
    [records, query],
  );
  useEffect(() => {
    if (!query || isLoading || error) return;
    announce(
      `${matches.length} ${matches.length === 1 ? 'record' : 'records'} found.`,
    );
  }, [announce, error, isLoading, matches.length, query]);

  function submitSearch() {
    const nextQuery = inputValue.trim();
    setQuery(nextQuery);

    const url = new URL(window.location.href);
    if (nextQuery) url.searchParams.set('q', nextQuery);
    else url.searchParams.delete('q');
    window.history.replaceState(null, '', url);
  }

  function clearSearch() {
    setInputValue('');
    setQuery('');
    const url = new URL(window.location.href);
    url.searchParams.delete('q');
    window.history.replaceState(null, '', url);
  }

  function handleInputChange(value) {
    setInputValue(value);
    if (!value) clearSearch();
  }

  return (
    <Layout
      height="fill"
      contentWidth={1200}
      defaultHasDividers
      header={
        <LayoutHeader label="Midstate Title header">
          <HStack gap={3} vAlign="center" wrap="wrap">
            <Heading level={1}>Midstate Title</Heading>
            <Text type="supporting">Title record search</Text>
            <StackItem size="fill" />
            <Text type="supporting" hasTabularNumbers>
              {isUnlocked ? `${records.length} records` : 'Locked'}
            </Text>
          </HStack>
        </LayoutHeader>
      }
      content={
        !isUnlocked ? (
        <LayoutContent padding={4} label="Unlock title records">
          <VStack gap={4}>
            <VStack gap={1}>
              <Heading level={2}>Enter the password</Heading>
              <Text color="secondary">
                The title records are encrypted. They are unlocked in this browser tab only.
              </Text>
            </VStack>
            <HStack gap={2} vAlign="end" wrap="wrap">
              <StackItem size="fill">
                <TextInput
                  type="password"
                  label="Password"
                  value={password}
                  onChange={value => setPassword(value)}
                  onEnter={unlock}
                  size="lg"
                  width="100%"
                  hasAutoFocus
                  isLoading={isLoading || isUnlocking}
                  isDisabled={Boolean(error)}
                  disabledMessage={error || undefined}
                  status={unlockError ? {type: 'error', message: unlockError} : undefined}
                />
              </StackItem>
              <Button
                label="Unlock"
                variant="primary"
                size="lg"
                onClick={unlock}
                isDisabled={!password || !envelope || isUnlocking}
              />
            </HStack>
            {error ? (
              <Banner status="error" title="Records unavailable" description={error} />
            ) : null}
          </VStack>
        </LayoutContent>
        ) : (
        <LayoutContent padding={4} label="Title records">
          <VStack gap={6}>
            <VStack gap={1}>
              <Heading level={2}>Search title records</Heading>
              <Text color="secondary">
                Look up a name or search by address, county, invoice number, or date.
              </Text>
            </VStack>

            <HStack gap={2} vAlign="end" wrap="wrap">
              <StackItem size="fill">
                <TextInput
                  label="Name or record detail"
                  value={inputValue}
                  onChange={handleInputChange}
                  onEnter={submitSearch}
                  placeholder="Example: Smith or 2018-220"
                  hasClear
                  size="lg"
                  width="100%"
                  isLoading={isLoading}
                  isDisabled={Boolean(error)}
                  disabledMessage={error || undefined}
                />
              </StackItem>
              <Button
                label="Search"
                variant="primary"
                size="lg"
                onClick={submitSearch}
                isDisabled={!inputValue.trim() || isLoading || Boolean(error)}
              />
            </HStack>

            {error ? (
              <Banner
                status="error"
                title="Records unavailable"
                description={error}
              />
            ) : null}

            {query && exactMatch && !isLoading && !error ? (
              <Banner
                status="warning"
                title="Exact name found in the title file"
                description={`At least one record uses “${query}”. Review the matching metadata below.`}
              />
            ) : null}

            {!query && !error ? (
              <EmptyState
                title="Search the title file"
                description={`Enter a name or another record detail to check the ${records.length} records.`}
                headingLevel={2}
              />
            ) : null}

            {query && !isLoading && !error ? (
              <VStack gap={3}>
                <HStack gap={2} vAlign="center">
                  <Heading level={2}>Search results</Heading>
                  <Badge label={matches.length} variant="neutral" />
                </HStack>

                {matches.length ? (
                  <VStack gap={3}>
                    <Table
                      data={sortedMatches}
                      plugins={{sortable}}
                      columns={columns}
                      idKey="id"
                      density="compact"
                      dividers="rows"
                      hasHover
                      textOverflow="wrap"
                      rowIndexStart={1}
                      rowCount={matches.length}
                    />
                  </VStack>
                ) : (
                  <EmptyState
                    title="No similar records"
                    description="Try a shorter name, a county, an address, or an invoice number."
                    actions={
                      <Button
                        label="Clear search"
                        variant="secondary"
                        onClick={clearSearch}
                      />
                    }
                    headingLevel={3}
                  />
                )}
              </VStack>
            ) : null}

            <Text type="supporting" color="secondary">
              Results only reflect the published CSV and are not a legal determination of title availability.
            </Text>
          </VStack>
        </LayoutContent>
        )
      }
    />
  );
}
