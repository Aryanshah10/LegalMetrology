import { supabase } from './supabaseClient.js';

const L = window.L || window.leaflet;

// --- Tunable constants ---
const STATE_PROPERTY_KEY = 'NAME_1'; // change if your GeoJSON uses a different key
const GEOJSON_PATH = './india_states.geojson';
const MAP_CENTER = [22.9734, 78.6569];
const MAP_ZOOM = 5;

const THRESHOLDS = {
  HIGH: 40,
  MEDIUM: 15,
};

const COLORS = {
  NO_DATA: '#2a3550',
  LOW: '#f4d78a',
  MEDIUM: '#e8944a',
  HIGH: '#f08086',
};

let mapInstance = null;
let violationData = {};

function getColor(violationCount) {
  if (violationCount === undefined || violationCount === null) return COLORS.NO_DATA;
  if (violationCount > THRESHOLDS.HIGH) return COLORS.HIGH;
  if (violationCount > THRESHOLDS.MEDIUM) return COLORS.MEDIUM;
  if (violationCount > 0) return COLORS.LOW;
  return COLORS.NO_DATA;
}

function styleFeature(feature) {
  const stateName = feature.properties[STATE_PROPERTY_KEY];
  const stats = violationData[stateName];
  return {
    fillColor: getColor(stats ? stats.violation_count : undefined),
    weight: 1,
    color: '#4d8fe8',
    fillOpacity: 0.72,
  };
}

function onEachFeature(feature, layer) {
  const stateName = feature.properties[STATE_PROPERTY_KEY];
  const stats = violationData[stateName];
  const total = stats?.total_checks ?? 0;
  const violations = stats?.violation_count ?? 0;
  const rate = stats?.violation_rate ?? 0;

  layer.bindTooltip(
    `<strong>${stateName}</strong><br/>
     Checks: ${total}<br/>
     Violations: ${violations} (${rate}%)`,
    { sticky: true }
  );

  layer.on('click', () => {
    console.log('State clicked:', stateName, stats);
    // TODO: wire this to a drill-down panel later
  });
}

async function fetchViolationData() {
  const { data, error } = await supabase
    .from('heatmap_by_manufacturer_state')
    .select('*');

  if (error) {
    console.error('Supabase heatmap fetch error:', error);
    return {};
  }

  const map = {};
  data.forEach(row => {
    map[row.state_name] = row;
  });
  return map;
}

export async function initHeatmap() {
  // Guard: only initialize once. If already initialized, just fix sizing and exit.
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

  const [geoData, fetchedViolationData] = await Promise.all([
    fetch(GEOJSON_PATH).then(res => res.json()),
    fetchViolationData(),
  ]);

  violationData = fetchedViolationData;

  L.geoJSON(geoData, {
    style: styleFeature,
    onEachFeature: onEachFeature,
  }).addTo(mapInstance);

  // Fix Leaflet's "gray tile" bug when initialized inside a display:none container
  setTimeout(() => mapInstance.invalidateSize(), 0);
}