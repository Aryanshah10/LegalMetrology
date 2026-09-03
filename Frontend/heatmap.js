import { supabase } from './supabaseClient.js';

// --- Tunable constants ---
const STATE_PROPERTY_KEY = 'NAME_1'; // confirm this matches your GeoJSON
const GEOJSON_PATH = './india_states.geojson';
const MAP_CENTER = [22.9734, 78.6569];
const MAP_ZOOM = 5;

// Fit to actual data spread — adjust if your dataset changes meaningfully
const RATE_THRESHOLDS = {
  HIGH: 47,
  MEDIUM: 40,
};

const COLORS = {
  NO_DATA: '#2a3550',
  NORMAL: '#7fd89a',  // green
  MEDIUM: '#f0a94e',  // orange
  HIGH: '#e0454f',    // red
};

const TOP_N = 3;

let mapInstance = null;
let stateStats = {};
let topCitiesByState = {};
let violationsByState = {};

function getStatusLabel(rate) {
  if (rate > RATE_THRESHOLDS.HIGH) return 'High';
  if (rate > RATE_THRESHOLDS.MEDIUM) return 'Medium';
  return 'Normal';
}

function getColor(rate) {
  if (rate === undefined || rate === null) return COLORS.NO_DATA;
  if (rate > RATE_THRESHOLDS.HIGH) return COLORS.HIGH;
  if (rate > RATE_THRESHOLDS.MEDIUM) return COLORS.MEDIUM;
  return COLORS.NORMAL;
}

function formatIssueType(issue) {
  if (!issue) return 'Unknown';
  return issue.replace(/_/g, ' ').replace(/\b\w/g, c => c.toUpperCase());
}

function styleFeature(feature) {
  const stateName = feature.properties[STATE_PROPERTY_KEY];
  const stats = stateStats[stateName];
  return {
    fillColor: getColor(stats ? stats.violation_rate : undefined),
    weight: 1,
    color: '#4d8fe8',
    fillOpacity: 0.72,
  };
}

function buildPopupHTML(stateName) {
  const stats = stateStats[stateName];

  if (!stats) {
    return `<strong>${stateName}</strong><br/>No inspection data yet.`;
  }

  const statusLabel = getStatusLabel(stats.violation_rate);
  const cities = (topCitiesByState[stateName] || []).slice(0, TOP_N);
  const issues = (violationsByState[stateName] || []).slice(0, TOP_N);

  const citiesHTML = cities.length
    ? cities.map(c => `${c.manufacturer_city} (${c.violation_count})`).join(', ')
    : 'No violations recorded';

  const issuesHTML = issues.length
    ? issues.map(i => `${formatIssueType(i.issue_type)} (${i.issue_count})`).join(', ')
    : 'None';

  return `
    <div style="min-width: 220px; max-width: 260px;">
      <strong>${stateName}</strong> — <span style="font-weight:600;">${statusLabel} Zone</span><br/>
      <hr style="border-color: rgba(255,255,255,.15); margin: 6px 0;"/>
      Checks conducted: ${stats.total_checks}<br/>
      Violations found: ${stats.violation_count}<br/>
      Violation rate: ${stats.violation_rate}%<br/>
      <br/>
      <strong>Top violation cities:</strong><br/>${citiesHTML}<br/>
      <br/>
      <strong>Common violations:</strong><br/>${issuesHTML}
    </div>
  `;
}

function onEachFeature(feature, layer) {
  const stateName = feature.properties[STATE_PROPERTY_KEY];

  // Click to open a popup (auto-repositions to stay inside the map view,
  // unlike a hover tooltip which just follows the cursor off-screen)
  layer.on('click', () => {
    layer.bindPopup(buildPopupHTML(stateName), { maxWidth: 280 }).openPopup();
  });

  // Subtle highlight on hover so it's still clear the state is interactive
  layer.on('mouseover', () => {
    layer.setStyle({ weight: 2.5, color: '#f7f9fc' });
  });
  layer.on('mouseout', () => {
    layer.setStyle({ weight: 1, color: '#4d8fe8' });
  });
}

async function fetchAllHeatmapData() {
  const [statsRes, citiesRes, violationsRes] = await Promise.all([
    supabase.from('heatmap_by_manufacturer_state').select('*'),
    supabase.from('heatmap_top_cities').select('*'),
    supabase.from('heatmap_common_violations').select('*'),
  ]);

  if (statsRes.error) console.error('Stats fetch error:', statsRes.error);
  if (citiesRes.error) console.error('Cities fetch error:', citiesRes.error);
  if (violationsRes.error) console.error('Violations fetch error:', violationsRes.error);

  const statsMap = {};
  (statsRes.data || []).forEach(row => { statsMap[row.state_name] = row; });

  const citiesMap = {};
  (citiesRes.data || []).forEach(row => {
    if (!citiesMap[row.state_name]) citiesMap[row.state_name] = [];
    citiesMap[row.state_name].push(row);
  });

  const violationsMap = {};
  (violationsRes.data || []).forEach(row => {
    if (!violationsMap[row.state_name]) violationsMap[row.state_name] = [];
    violationsMap[row.state_name].push(row);
  });

  return { statsMap, citiesMap, violationsMap };
}

export async function initHeatmap() {
  if (mapInstance) {
    setTimeout(() => mapInstance.invalidateSize(), 0);
    return;
  }

  const container = document.getElementById('heatmap-map');
  if (!container) {
    console.error('heatmap-map container not found in DOM');
    return;
  }

  mapInstance = L.map('heatmap-map').setView(MAP_CENTER, MAP_ZOOM);

  L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
    attribution: '&copy; OpenStreetMap contributors',
  }).addTo(mapInstance);

  const [geoData, { statsMap, citiesMap, violationsMap }] = await Promise.all([
    fetch(GEOJSON_PATH).then(res => res.json()),
    fetchAllHeatmapData(),
  ]);

  stateStats = statsMap;
  topCitiesByState = citiesMap;
  violationsByState = violationsMap;

  L.geoJSON(geoData, {
    style: styleFeature,
    onEachFeature: onEachFeature,
  }).addTo(mapInstance);

  setTimeout(() => mapInstance.invalidateSize(), 0);
}