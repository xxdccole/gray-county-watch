// Only individually reviewed, public URLs. No discovery result is fetched.
const MB = 1024 * 1024;
const origin = 'https://www.ksdot.gov';
export const SOURCES = Object.freeze([
  { id: 'ksdot-local-projects-index', url: origin + '/about/our-organization/divisions/engineering-and-design/local-projects',
    kind: 'html', markers: ['local projects', 'county engineer'], maxBytes: 2 * MB,
    purpose: 'discover county engineer annual reports; review candidates before intake' },
  { id: 'ksdot-county-engineers-2024', url: origin + '/home/showpublisheddocument/1603/638991559088170000',
    kind: 'pdf', maxBytes: 16 * MB, reportYear: 2024,
    purpose: 'county engineers annual summary; verify Gray County row and mileage definition before use' },
  { id: 'ksdot-mileage-index', url: origin + '/about/our-organization/divisions/planning-and-development/traffic-data-reports/mileage-and-travel-in-kansas',
    kind: 'html', markers: ['mileage and travel', 'mileage by county'], maxBytes: 2 * MB,
    purpose: 'discover annual mileage reports; review candidates before intake' },
  { id: 'ksdot-rural-nonstate-mileage-2024', url: origin + '/home/showpublisheddocument/9318/638944295972930000',
    kind: 'pdf', maxBytes: 16 * MB, reportYear: 2024,
    purpose: 'non-state rural non-corporate road miles; not necessarily county-maintained miles' },
].map(Object.freeze));
