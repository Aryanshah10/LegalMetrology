import { createClient } from 'https://cdn.jsdelivr.net/npm/@supabase/supabase-js@2/+esm';

const SUPABASE_URL = 'https://aqynarrltvwqueubjwjg.supabase.co';
const SUPABASE_ANON_KEY = 'eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6ImFxeW5hcnJsdHZ3cXVldWJqd2pnIiwicm9sZSI6ImFub24iLCJpYXQiOjE3ODc5Mjk5MjgsImV4cCI6MjEwMzUwNTkyOH0.KQ5KmfTeow3EcbaWQu07eavLDkuRN7TeC_U02D1RMS4';

export const supabase = createClient(SUPABASE_URL, SUPABASE_ANON_KEY);