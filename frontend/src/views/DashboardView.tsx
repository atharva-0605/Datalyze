import React, { useState, useEffect, useMemo } from 'react';
import axios from 'axios';
import { useNavigate, useLocation } from 'react-router-dom';
import { useDatasets } from '../hooks/useDatasets';
import { useWorkspace } from '../context/WorkspaceContext';
import { ErrorBoundary } from '../components/ErrorBoundary';
import { useAuth } from '../context/AuthContext';
import { MultiplayerCanvas } from '../components/MultiplayerCanvas';
import { AnalyticsWorkbench } from '../components/AnalyticsWorkbench';
import { SafeMarkdown } from '../components/SafeMarkdown';
import {
  ResponsiveContainer,
  AreaChart,
  Area,
  BarChart,
  Bar,
  LineChart,
  Line,
  PieChart,
  Pie,
  Cell,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Legend,
  ComposedChart,
  ScatterChart,
  Scatter,
  RadarChart,
  Radar,
  PolarGrid,
  PolarAngleAxis,
  PolarRadiusAxis,
  RadialBarChart,
  RadialBar,
  Treemap,
  FunnelChart,
  Funnel,
  LabelList
} from 'recharts';
import {
  Activity,
  BarChart3,
  LineChart as LucideLineChart,
  AreaChart as LucideAreaChart,
  PieChart as LucidePieChart,
  Layers,
  Compass,
  LayoutGrid,
  Filter,
  Tv,
  Database,
  Sliders,
  Loader2,
  Trash,
  Plus,
  DollarSign,
  FileText,
  ChevronRight,
  Download,
  Mic
} from 'lucide-react';

const PALETTES: Record<string, string[]> = {
  blue: ['#059669', '#0D9488', '#10B981', '#34D399', '#6EE7B7'],
  emerald: ['#059669', '#047857', '#0D9488', '#10B981', '#34D399'],
  amber: ['#b45309', '#d97706', '#f59e0b', '#fbbf24', '#fcd34d'],
  rose: ['#e11d48', '#be123c', '#f43f5e', '#fb7185', '#fda4af'],
  violet: ['#0F766E', '#0D9488', '#14B8A6', '#2DD4BF', '#5EEAD4'],
  cyan: ['#0891b2', '#0e7490', '#06b6d4', '#22d3ee', '#67e8f9']
};

const CHART_TYPES = [
  { name: 'area', label: 'Area Chart', icon: LucideAreaChart },
  { name: 'bar', label: 'Clustered Bar', icon: BarChart3 },
  { name: 'line', label: 'Line Chart', icon: LucideLineChart },
  { name: 'pie', label: 'Pie Chart', icon: LucidePieChart },
  { name: 'donut', label: 'Donut Chart', icon: LucidePieChart },
  { name: 'scatter', label: 'Scatter Plot', icon: Layers },
  { name: 'composed', label: 'Composed Combo', icon: Layers },
  { name: 'radar', label: 'Radar Metric', icon: Compass },
  { name: 'radialbar', label: 'Radial Bar', icon: Compass },
  { name: 'treemap', label: 'Treemap Dist', icon: LayoutGrid },
  { name: 'funnel', label: 'Funnel Stage', icon: Filter },
  { name: 'linestepped', label: 'Stepped Line', icon: LucideLineChart },
  { name: 'areaspline', label: 'Spline Area', icon: LucideAreaChart },
  { name: 'kagitrend', label: 'Kagi Trend', icon: LucideLineChart },
  { name: 'card', label: 'Card KPI', icon: Tv }
];

const isIdColumn = (colName: string | null | undefined): boolean => {
  if (!colName) return false;
  return /(^id$|_id$|^record_?id$|^row_?id$|^uuid$|^guid$|^index$|^key$)/i.test(colName.trim());
};

const humanizeColumnName = (colName: string | null | undefined): string => {
  if (!colName) return '';
  return colName.replace(/_/g, ' ').replace(/\s+/g, ' ').trim();
};

const formatTotalLabel = (colName: string | null | undefined): string => {
  const clean = humanizeColumnName(colName);
  if (!clean) return 'Total';
  return /^total\b/i.test(clean) ? clean : `Total ${clean}`;
};

const round2 = (value: number): number => Math.round(value * 100) / 100;

const formatChartValue = (value: any): string => {
  if (value === null || value === undefined || value === '') return 'N/A';
  const num = typeof value === 'number' ? value : Number(value);
  if (Number.isNaN(num)) return String(value);
  return num.toLocaleString(undefined, { maximumFractionDigits: 2 });
};

const getFileExtLabel = (filename?: string): string => {
  if (!filename || !filename.includes('.')) return '';
  return `.${filename.split('.').pop()!.toUpperCase()}`;
};

const isSplineApplicable = (chartType: string): boolean => {
  const t = String(chartType).toLowerCase();
  return t === 'line' || t === 'area' || t === 'areaspline' || t === 'composed';
};

const parseWidgetAggregation = (filtersJson?: string | null): 'sum' | 'mean' | 'count' => {
  if (!filtersJson) return 'sum';
  try {
    const parsed = JSON.parse(filtersJson);
    if (parsed && ['sum', 'mean', 'count'].includes(parsed.aggregation)) {
      return parsed.aggregation;
    }
  } catch {}
  return 'sum';
};

const encodeWidgetAggregation = (agg: 'sum' | 'mean' | 'count', existing?: string | null): string => {
  let obj: Record<string, any> = {};
  if (existing) {
    try {
      const parsed = JSON.parse(existing);
      if (parsed && typeof parsed === 'object') obj = parsed;
    } catch {}
  }
  return JSON.stringify({ ...obj, aggregation: agg });
};

const DISTINCT_SERIES_COLORS = ['#059669', '#2563EB', '#D97706', '#7C3AED', '#0D9488', '#DC2626', '#0891B2', '#64748B'];

const mapIconNameToStyle = (name: string): string => {
  switch (name) {
    case 'bar':
    case 'barstacked':
    case 'waterfall':
      return 'Bar';
    case 'line':
    case 'linestepped':
    case 'kagitrend':
      return 'Line';
    case 'area':
    case 'areaspline':
      return 'Smooth Area';
    case 'radialbar':
      return 'Radial Speedometer Gauge';
    case 'pie':
    case 'donut':
      return 'Donut Ring Chart';
    case 'scatter':
      return 'Scatter-Heatmap Grid';
    case 'radar':
      return 'Radar Cluster Web';
    default:
      return 'Interactive Tabular Grid Matrix';
  }
};

const mapStyleToIconName = (style: string): string => {
  switch (style) {
    case 'Bar':
      return 'bar';
    case 'Line':
      return 'line';
    case 'Smooth Area':
      return 'area';
    case 'Radial Speedometer Gauge':
      return 'radialbar';
    case 'Donut Ring Chart':
      return 'pie';
    case 'Scatter-Heatmap Grid':
      return 'scatter';
    case 'Radar Cluster Web':
      return 'radar';
    default:
      return 'card';
  }
};

const TEMPLATE_LABELS: Record<string, string> = {
  'productivity_time': "Productivity & Time Optimization",
  'operations_logistics': "Operations & Logistics",
  'compliance_audit': "Compliance & Governance Audit",
  'commercial_revenue': "Commercial Revenue & Market Performance"
};

const isCurrencyColumn = (colName: string | null | undefined): boolean => {
  if (!colName) return false;
  return /(revenue|sales|income|profit|price|cost|tax|vat|charge|salary|amount|budget|fee|payment)/i.test(colName);
};

const formatMetricValue = (value: number | null, colName: string | null | undefined): string => {
  if (value === null || Number.isNaN(value)) return 'N/A';
  const formatted = value.toLocaleString(undefined, { maximumFractionDigits: 2 });
  return isCurrencyColumn(colName) ? `$${formatted}` : formatted;
};

interface Widget {
  id: string;
  uuid?: string;
  title: string;
  type: string;
  xAxisColumn: string;
  yAxisColumn: string;
  xAxisKey?: string;
  yAxisKey?: string;
  aggregation?: 'sum' | 'mean' | 'count';
  showLabels: boolean;
  showGrid: boolean;
  smooth: boolean;
  colorPalette: string;
  dataset_uuid?: string | null;
  filters_json?: string | null;
  layout_order?: number;
}

export const DashboardView: React.FC = () => {
  const navigate = useNavigate();
  const location = useLocation();
  const { datasets, fetchDatasets, getAiSummary, getDatasetRecordsWithMeta, downloadDatasetFile } = useDatasets();
  const { activeWorkspaceId, canEditData } = useWorkspace();
  const { user } = useAuth();
  const userEmail = user?.email || '';
  
  const [selectedDatasetUuid, setSelectedDatasetUuid] = useState<string>('');
  const [activeTemplateName, setActiveTemplateName] = useState<string | null>(null);
  const [activeTemplateId, setActiveTemplateId] = useState<string | null>(null);
  
  const handleSliderTick = (growth: number, attrition: number) => {
    setGrowthRate(growth);
    setAttritionRate(attrition);
  };
  
  // Dynamic dataset records state
  const [records, setRecords] = useState<Record<string, any>[]>([]);
  const [recordsMeta, setRecordsMeta] = useState<{ totalRows: number; returnedRows: number; isTruncated: boolean }>({
    totalRows: 0,
    returnedRows: 0,
    isTruncated: false,
  });
  const [recordsLoading, setRecordsLoading] = useState<boolean>(false);
  const [aiEngineStatus, setAiEngineStatus] = useState<string>('checking');

  const activeDataset = datasets.find((d) => d.uuid === selectedDatasetUuid);

  // Widget layout catalog array
  const [widgets, setWidgets] = useState<Widget[]>([]);
  const [selectedWidgetId, setSelectedWidgetId] = useState<string | null>(null);

  // Collapsible Right Sidebar State
  const [isSidebarOpen, setIsSidebarOpen] = useState<boolean>(true);

  interface ActiveFilter {
    key: string;
    value: any;
  }

  // Cross-Filter State Engine
  const [activeFilter, setActiveFilter] = useState<{ column: string; value: any } | null>(null);
  const [dashboardFilter, setDashboardFilter] = useState<ActiveFilter | null>(null);

  const visibleData = useMemo(() => {
    if (!dashboardFilter) return records;
    return records.filter(row => row[dashboardFilter.key] === dashboardFilter.value);
  }, [records, dashboardFilter]);

  // AI summary states
  const [aiSummary, setAiSummary] = useState<string | null>(null);
  const [aiSummaryLoading, setAiSummaryLoading] = useState<boolean>(false);

  // What-If Simulation Controls (default 0% so KPIs reflect actual dataset values)
  const [growthRate, setGrowthRate] = useState<number>(0);
  const [attritionRate, setAttritionRate] = useState<number>(0);

  // PowerPoint Report Builder Modal States
  const [showPptxModal, setShowPptxModal] = useState<boolean>(false);
  const [pptxSections, setPptxSections] = useState<Record<string, boolean>>({
    health: true,
    simulation: true,
    segmentation: true
  });
  const [pptxGenerating, setPptxGenerating] = useState<boolean>(false);

  // Portable Interactive HTML Dashboard Export States
  const [showInteractiveExportModal, setShowInteractiveExportModal] = useState<boolean>(false);
  const [interactiveExporting, setInteractiveExporting] = useState<boolean>(false);
  const [interactiveExportStatus, setInteractiveExportStatus] = useState<{ tone: 'success' | 'error'; message: string } | null>(null);
  const [wbForecastSnapshot, setWbForecastSnapshot] = useState<any | null>(null);
  const [wbClusteringSnapshot, setWbClusteringSnapshot] = useState<any | null>(null);

  // Conversational Analyst Chat Session State
  interface ChatMessage {
    sender: 'user' | 'assistant';
    text: string;
    chartType?: string;
    chartData?: any[];
    status?: string;
    operation?: string | null;
    selectedColumns?: string[];
    appliedFilters?: Array<Record<string, any>>;
    recordsAnalyzed?: number;
    totalRows?: number;
    limitations?: string[];
    retryQuery?: string;
  }

  const makeSessionId = () => `session_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 8)}`;
  const [sessionId, setSessionId] = useState<string>(makeSessionId);
  const [messages, setMessages] = useState<ChatMessage[]>([
    { sender: 'assistant', text: 'Select a dataset and ask a question. All numbers are calculated by the backend from actual columns.' }
  ]);
  const [suggestedQuestions, setSuggestedQuestions] = useState<string[]>([]);
  const [nlpQuery, setNlpQuery] = useState<string>('');
  const [nlpLoading, setNlpLoading] = useState<boolean>(false);
  const [isRecording, setIsRecording] = useState<boolean>(false);
  const [voiceNotice, setVoiceNotice] = useState<string | null>(null);
  const [aiSummarySource, setAiSummarySource] = useState<'ai' | 'deterministic' | null>(null);
  const [aiSummaryLimitations, setAiSummaryLimitations] = useState<string[]>([]);
  const [aiStructuredInsights, setAiStructuredInsights] = useState<any | null>(null);

  const isVoiceSupported = typeof window !== 'undefined' && Boolean((window as any).SpeechRecognition || (window as any).webkitSpeechRecognition);

  const handleStartNewConversation = () => {
    setSessionId(makeSessionId());
    setVoiceNotice(null);
    setMessages([
      {
        sender: 'assistant',
        text: activeDataset
          ? `Started a fresh conversation for "${activeDataset.filename}". Ask any analytical question.`
          : 'Started a fresh conversation. Select a dataset to begin.'
      }
    ]);
  };

  const handleVoiceQueryClick = () => {
    if (nlpLoading) return;
    const SpeechRecognition = (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition;
    if (!SpeechRecognition) {
      setVoiceNotice('Voice input is not supported in this browser. Please type your question.');
      return;
    }
    setVoiceNotice(null);

    const recognition = new SpeechRecognition();
    recognition.continuous = false;
    recognition.lang = 'en-US';
    recognition.interimResults = false;

    recognition.onstart = () => setIsRecording(true);
    recognition.onerror = (event: any) => {
      setVoiceNotice(`Voice input error: ${event?.error || 'microphone unavailable'}.`);
      setIsRecording(false);
    };
    recognition.onend = () => setIsRecording(false);
    recognition.onresult = (event: any) => {
      const transcript = event.results?.[0]?.[0]?.transcript;
      if (transcript) {
        setNlpQuery(transcript);
        triggerNlpQueryDirectly(transcript);
      }
    };
    recognition.start();
  };

  const triggerNlpQueryDirectly = async (queryText: string) => {
    const clean = queryText.trim();
    if (!clean || !selectedDatasetUuid || !activeWorkspaceId || nlpLoading) return;

    setMessages(prev => [...prev, { sender: 'user', text: clean }]);
    setNlpLoading(true);
    setVoiceNotice(null);

    try {
      const response = await axios.post('/api/v1/query/chat', {
        session_id: sessionId,
        dataset_uuid: selectedDatasetUuid,
        message: clean,
      }, {
        headers: {
          'X-Workspace-ID': String(activeWorkspaceId)
        }
      });

      const {
        answer_text,
        data,
        chart_hint,
        status: chatStatus,
        operation,
        selected_columns,
        applied_filters,
        records_analyzed,
        total_rows,
        limitations,
      } = response.data;

      setMessages(prev => [...prev, {
        sender: 'assistant',
        text: answer_text,
        status: chatStatus,
        chartType: chatStatus === 'error' || chatStatus === 'clarification' ? 'none' : chart_hint,
        chartData: chatStatus === 'error' || chatStatus === 'clarification' ? [] : data,
        operation: operation || null,
        selectedColumns: selected_columns || [],
        appliedFilters: applied_filters || [],
        recordsAnalyzed: records_analyzed || 0,
        totalRows: total_rows || 0,
        limitations: limitations || [],
        retryQuery: chatStatus === 'error' ? clean : undefined,
      }]);
    } catch (err: any) {
      const errMsg = err.response?.data?.detail || err.message || 'Connection error.';
      setMessages(prev => [...prev, {
        sender: 'assistant',
        text: `Error: ${errMsg}`,
        status: 'error',
        retryQuery: clean,
      }]);
    } finally {
      setNlpLoading(false);
    }
  };

  // ML & AI Narrative State Definitions
  const [forecastActive, setForecastActive] = useState<boolean>(false);
  const [forecastProjection, setForecastProjection] = useState<number[]>([]);
  const [forecastWhatIf, setForecastWhatIf] = useState<number[]>([]);
  const [, setWhatIfSlider] = useState<number>(0);

  const [, setSegmentationActive] = useState<boolean>(false);
  const [, setClusterAssignments] = useState<any[]>([]);

  const [narratives, setNarratives] = useState<Record<string, string>>({});
  const [narrativesLoading, setNarrativesLoading] = useState<boolean>(false);
  const [activeBranchFilter, setActiveBranchFilter] = useState<string | null>(null);
  const [insightsVisible, setInsightsVisible] = useState<boolean>(false);
  // Poll live AI status for console badge (never hardcode ONLINE)
  useEffect(() => {
    let active = true;
    const loadAiStatus = async () => {
      try {
        const res = await axios.get('/api/v1/health', { timeout: 6000 });
        if (active) setAiEngineStatus(String(res.data?.ai_engine || 'unknown'));
      } catch {
        if (active) setAiEngineStatus('offline');
      }
    };
    loadAiStatus();
    return () => { active = false; };
  }, [activeWorkspaceId]);

  const [kpiLabels, setKpiLabels] = useState<{ sales: string; profit: string; tax: string }>({ sales: '', profit: '', tax: '' });

  // Reset forecasting, clustering, and narrative states on dataset change
  useEffect(() => {
    setForecastActive(false);
    setForecastProjection([]);
    setForecastWhatIf([]);
    setWhatIfSlider(0);
    setSegmentationActive(false);
    setClusterAssignments([]);
    setNarratives({});
    setInsightsVisible(false);
    setDashboardFilter(null);
    setKpiLabels({ sales: '', profit: '', tax: '' });
  }, [selectedDatasetUuid]);

  // What Changed While You Were Away Digest States
  const [digestItems, setDigestItems] = useState<{ text: string; icon: string }[]>([]);
  const [showDigestBanner, setShowDigestBanner] = useState<boolean>(false);


  const fetchDigestBriefing = async () => {
    if (!activeWorkspaceId) return;
    try {
      const response = await axios.get('/api/v1/digest/');
      if (response.data && response.data.items && response.data.items.length > 0) {
        setDigestItems(response.data.items);
        setShowDigestBanner(true);
      }
    } catch (err) {
      console.error("Failed to load user digest briefing:", err);
    }
  };

  // Load registered datasets on startup and whenever activeWorkspaceId changes
  useEffect(() => {
    // Clear stale widgets immediately when workspace changes
    setWidgets([]);
    setSelectedWidgetId(null);
    fetchDatasets();
    setSelectedDatasetUuid('');
    setRecords([]);
    setAiSummary(null);
    fetchDigestBriefing();
    if (activeWorkspaceId) {
      const key = `dashboard_layout_ws_${activeWorkspaceId}`;
      const saved = localStorage.getItem(key);
      if (saved) {
        try {
          const parsed = JSON.parse(saved);
          if (parsed && typeof parsed === 'object' && parsed.templateKey) {
            setActiveTemplateId(parsed.templateKey);
            setActiveTemplateName(localStorage.getItem(`active_layout_name_ws_${activeWorkspaceId}`) || parsed.templateKey);
            if (parsed.configs && parsed.configs.length > 0) {
              setChartConfigs(parsed.configs);
            } else {
              setChartConfigs([]);
            }
            return;
          }
        } catch (e) {
          // Fallback if saved as plain template ID string
          setActiveTemplateId(saved);
          setActiveTemplateName(localStorage.getItem(`active_layout_name_ws_${activeWorkspaceId}`) || saved);
          setChartConfigs([]);
          return;
        }
      }
      // Default neutral state (never assume productivity/retail template)
      setActiveTemplateId('custom');
      setActiveTemplateName('Custom Dataset');
      setChartConfigs([]);
    } else {
      setActiveTemplateId(null);
      setActiveTemplateName(null);
      setChartConfigs([]);
    }
  }, [activeWorkspaceId, fetchDatasets]);

  // Auto-select initial dataset (supports ?dataset=<uuid> from Marketplace clone)
  useEffect(() => {
    if (datasets.length > 0 && !selectedDatasetUuid) {
      const params = new URLSearchParams(location.search);
      const queryUuid = params.get('dataset');
      const savedUuid = localStorage.getItem('selected_dataset_uuid');
      if (queryUuid && datasets.some(d => d.uuid === queryUuid)) {
        setSelectedDatasetUuid(queryUuid);
        handleDatasetSelectChange(queryUuid);
      } else if (savedUuid && datasets.some(d => d.uuid === savedUuid)) {
        setSelectedDatasetUuid(savedUuid);
        handleDatasetSelectChange(savedUuid);
        localStorage.removeItem('selected_dataset_uuid');
      } else {
        setSelectedDatasetUuid(datasets[0].uuid);
        handleDatasetSelectChange(datasets[0].uuid);
      }
    }
  }, [datasets, selectedDatasetUuid, location.search]);

  // Clear & reload persisted backend widgets for the active workspace and dataset
  useEffect(() => {
    setWidgets((prev) => prev.filter((p) => !p.uuid));
    if (!activeWorkspaceId || !selectedDatasetUuid) return;
    let active = true;
    axios.get<Array<any>>('/api/v1/widgets/', {
      params: { dataset_uuid: selectedDatasetUuid },
      headers: { 'X-Workspace-ID': String(activeWorkspaceId) },
    }).then((res) => {
      if (!active) return;
      const persisted: Widget[] = (res.data || []).map((w) => ({
        id: w.uuid,
        uuid: w.uuid,
        title: w.title,
        type: w.type,
        xAxisColumn: w.xAxisColumn || '',
        yAxisColumn: w.yAxisColumn || '',
        xAxisKey: w.xAxisKey || w.xAxisColumn || '',
        yAxisKey: w.yAxisKey || w.yAxisColumn || '',
        showLabels: Boolean(w.showLabels),
        showGrid: Boolean(w.showGrid),
        smooth: Boolean(w.smooth),
        colorPalette: w.colorPalette || 'blue',
        aggregation: parseWidgetAggregation(w.filters_json),
        dataset_uuid: w.dataset_uuid,
        filters_json: w.filters_json,
        layout_order: w.layout_order || 0,
      }));
      if (persisted.length > 0) {
        setWidgets((prev) => {
          const core = prev.filter((p) => !p.uuid);
          return [...core, ...persisted];
        });
      }
    }).catch((err) => {
      console.error('Failed to load persisted widgets:', err);
    });
    return () => { active = false; };
  }, [activeWorkspaceId, selectedDatasetUuid]);

  // Seed simulation defaults from template config if available
  useEffect(() => {
    if (selectedDatasetUuid) {
      const savedConfigStr = localStorage.getItem('healed_template_config');
      if (savedConfigStr) {
        try {
          const config = JSON.parse(savedConfigStr);
          if (config.slider_growth !== undefined) {
            setGrowthRate(Math.round(config.slider_growth * 100));
          }
          localStorage.removeItem('healed_template_config');
        } catch (e) {
          console.error("Failed to parse healed template config:", e);
        }
      }
    }
  }, [selectedDatasetUuid]);

  // Fetch raw records and AI Summary on selected dataset change
  useEffect(() => {
    if (selectedDatasetUuid) {
      setRecords([]);
      setRecordsMeta({ totalRows: 0, returnedRows: 0, isTruncated: false });
      setRecordsLoading(true);
      getDatasetRecordsWithMeta(selectedDatasetUuid)
        .then((res) => {
          setRecords(res.records);
          setRecordsMeta({
            totalRows: res.totalRows,
            returnedRows: res.returnedRows,
            isTruncated: res.isTruncated,
          });
        })
        .catch((err) => {
          console.error('Failed to load dataset records:', err);
        })
        .finally(() => {
          setRecordsLoading(false);
        });

      // Reset chat context and summary on dataset change (do NOT auto-fire Groq summary on load)
      setAiSummary(null);
      setAiSummarySource(null);
      setAiSummaryLimitations([]);
      setAiStructuredInsights(null);
      setAiSummaryLoading(false);
      setSuggestedQuestions([]);
      setSessionId(makeSessionId());
      setVoiceNotice(null);
      setMessages([
        { sender: 'assistant', text: 'Ask questions about this dataset. Calculations are executed deterministically from actual columns.' }
      ]);

      if (activeWorkspaceId) {
        axios.get('/api/v1/query/suggestions', {
          params: { dataset_uuid: selectedDatasetUuid },
          headers: { 'X-Workspace-ID': String(activeWorkspaceId) },
        }).then((res) => {
          setSuggestedQuestions(res.data?.suggestions || []);
        }).catch(() => setSuggestedQuestions([]));
      }

      // Clear filters on dataset change
      setActiveFilter(null);
      setActiveBranchFilter(null);
    }
  }, [selectedDatasetUuid, getDatasetRecordsWithMeta, getAiSummary]);



  // Extract all columns and filter for numeric ones
  const allColumns = useMemo(() => {
    return activeDataset?.health_report?.columns
      ? Object.keys(activeDataset.health_report.columns)
      : [];
  }, [activeDataset]);

  const datasetColumns = useMemo(() => {
    if (records.length > 0) {
      return Object.keys(records[0]);
    }
    return allColumns;
  }, [records, allColumns]);

  const numCols = useMemo(() => {
    if (!activeDataset || !activeDataset.health_report || !activeDataset.health_report.columns) {
      return [];
    }
    const cols = activeDataset.health_report.columns;
    return Object.keys(cols).filter((col) => {
      if (isIdColumn(col)) return false;
      const colInfo = cols[col];
      return (
        colInfo.inferred_type === 'numeric' ||
        colInfo.type.includes('int') ||
        colInfo.type.includes('float')
      );
    });
  }, [activeDataset]);

  const catCols = useMemo(() => {
    if (!activeDataset?.health_report?.columns) return [];
    const cols = activeDataset.health_report.columns;
    return Object.keys(cols).filter((col) => {
      if (isIdColumn(col)) return false;
      const colInfo = cols[col];
      return colInfo.inferred_type === 'categorical' || colInfo.inferred_type === 'boolean';
    });
  }, [activeDataset]);

  const dtCols = useMemo(() => {
    if (!activeDataset?.health_report?.columns) return [];
    const cols = activeDataset.health_report.columns;
    return Object.keys(cols).filter((col) => cols[col]?.inferred_type === 'datetime');
  }, [activeDataset]);

  // Column identification maps helper
  const getColByNames = (names: string[], fallback: string) => {
    const found = allColumns.find(col => names.some(n => col.toLowerCase() === n.toLowerCase()));
    return found || fallback;
  };

  const dateCol = dtCols[0] || getColByNames(['date', 'time', 'timestamp', 'check_in_timestamp'], '');

  interface CustomChartConfig {
    chartId: string;
    chartType: string;
    xAxisColumn: string;
    yAxisColumn: string;
    aggregation?: 'sum' | 'mean' | 'count' | 'none';
    title?: string;
  }

  /**
   * Domain-independent schema-aware chart planner.
   * Excludes ID columns, chooses compatible axis types, and only emits meaningful charts.
   */
  const planDefaultCharts = (
    columns: string[],
    colMeta: Record<string, any> = {}
  ): CustomChartConfig[] => {
    const nonIdCols = columns.filter((c) => !isIdColumn(c));
    const localNumCols = nonIdCols.filter((c) => {
      const info = colMeta[c];
      return info?.inferred_type === 'numeric' || String(info?.type || '').includes('int') || String(info?.type || '').includes('float');
    });
    const localDateCols = columns.filter((c) => colMeta[c]?.inferred_type === 'datetime');
    const localCatCols = nonIdCols.filter((c) => {
      const info = colMeta[c];
      return info?.inferred_type === 'categorical' || info?.inferred_type === 'boolean';
    });

    const num1 = localNumCols[0];
    const num2 = localNumCols[1];
    const dt1 = localDateCols[0];
    const cat1 = localCatCols[0];
    const cat2 = localCatCols[1] || cat1;
    const catDist = localCatCols[localCatCols.length - 1];

    const planned: CustomChartConfig[] = [];

    if (dt1 && num1) {
      planned.push({
        chartId: 'auto-trend',
        chartType: 'Line',
        xAxisColumn: dt1,
        yAxisColumn: num1,
        aggregation: 'sum',
        title: `${humanizeColumnName(num1)} Over Time`,
      });
    }
    if (cat1 && num1) {
      planned.push({
        chartId: 'auto-cat-sum',
        chartType: 'Bar',
        xAxisColumn: cat1,
        yAxisColumn: num1,
        aggregation: 'sum',
        title: `${formatTotalLabel(num1)} by ${humanizeColumnName(cat1)}`,
      });
    }
    if (cat2 && (num2 || num1) && !(cat2 === cat1 && (num2 || num1) === num1)) {
      const targetNum = num2 || num1;
      planned.push({
        chartId: 'auto-cat-avg',
        chartType: 'Bar',
        xAxisColumn: cat2,
        yAxisColumn: targetNum,
        aggregation: 'mean',
        title: `Average ${humanizeColumnName(targetNum)} by ${humanizeColumnName(cat2)}`,
      });
    }
    if (num1 && num2) {
      planned.push({
        chartId: 'auto-scatter',
        chartType: 'Scatter-Heatmap Grid',
        xAxisColumn: num1,
        yAxisColumn: num2,
        aggregation: 'none',
        title: `${humanizeColumnName(num1)} vs ${humanizeColumnName(num2)}`,
      });
    }
    if (catDist) {
      planned.push({
        chartId: 'auto-dist',
        chartType: 'Donut Ring Chart',
        xAxisColumn: catDist,
        yAxisColumn: catDist,
        aggregation: 'count',
        title: `Records by ${humanizeColumnName(catDist)}`,
      });
    }
    // Fallback strictly when dataset has only numeric or single-type columns
    if (planned.length === 0 && nonIdCols.length >= 1) {
      const col = localNumCols[0] || nonIdCols[0];
      planned.push({
        chartId: 'auto-table',
        chartType: 'Interactive Tabular Grid Matrix',
        xAxisColumn: nonIdCols[0],
        yAxisColumn: col,
        aggregation: 'none',
        title: `${humanizeColumnName(col)} Sample Records`,
      });
    }

    return planned;
  };

  const getTemplateBlueprint = (
    tKey: string,
    columns: string[]
  ): CustomChartConfig[] => {
    const colSet = new Set(columns);
    const keepValid = (list: CustomChartConfig[]) =>
      list.filter((c) => colSet.has(c.xAxisColumn) && colSet.has(c.yAxisColumn));

    if (tKey === 'operations_logistics') {
      return keepValid([
        { chartId: 'ops-transit-trend', chartType: 'Line', xAxisColumn: 'Date', yAxisColumn: 'Transit_Time_Min', aggregation: 'mean', title: 'Average Transit Time (min) Over Time' },
        { chartId: 'ops-value-region', chartType: 'Bar', xAxisColumn: 'Region', yAxisColumn: 'Order_Value', aggregation: 'sum', title: 'Total Order Value by Region' },
        { chartId: 'ops-transit-cat', chartType: 'Bar', xAxisColumn: 'Culinary_Category', yAxisColumn: 'Transit_Time_Min', aggregation: 'mean', title: 'Average Transit Time (min) by Category' },
        { chartId: 'ops-status-share', chartType: 'Donut Ring Chart', xAxisColumn: 'Delivery_Status', yAxisColumn: 'Delivery_Status', aggregation: 'count', title: 'Order Share by Delivery Status' },
        { chartId: 'ops-fee-trend', chartType: 'Smooth Area', xAxisColumn: 'Date', yAxisColumn: 'Dispatch_Fee', aggregation: 'sum', title: 'Dispatch Fees Over Time' },
        { chartId: 'ops-transit-rating', chartType: 'Scatter-Heatmap Grid', xAxisColumn: 'Transit_Time_Min', yAxisColumn: 'Customer_Rating', aggregation: 'none', title: 'Transit Time (min) vs Customer Rating' },
      ]);
    }
    if (tKey === 'commercial_revenue') {
      return keepValid([
        { chartId: 'rev-trend', chartType: 'Smooth Area', xAxisColumn: 'Date', yAxisColumn: 'Total_Revenue', aggregation: 'sum', title: 'Total Revenue Over Time' },
        { chartId: 'rev-product', chartType: 'Bar', xAxisColumn: 'Product_Line', yAxisColumn: 'Total_Revenue', aggregation: 'sum', title: 'Revenue by Product Line' },
        { chartId: 'rev-city', chartType: 'Bar', xAxisColumn: 'City', yAxisColumn: 'Gross_Income', aggregation: 'sum', title: 'Gross Income by City' },
        { chartId: 'rev-customer-share', chartType: 'Donut Ring Chart', xAxisColumn: 'Customer_Type', yAxisColumn: 'Customer_Type', aggregation: 'count', title: 'Invoices by Customer Type' },
        { chartId: 'rev-qty-trend', chartType: 'Line', xAxisColumn: 'Date', yAxisColumn: 'Quantity', aggregation: 'sum', title: 'Units Sold Over Time' },
        { chartId: 'rev-price-rating', chartType: 'Scatter-Heatmap Grid', xAxisColumn: 'Unit_Price', yAxisColumn: 'Rating', aggregation: 'none', title: 'Unit Price vs Customer Rating' },
      ]);
    }
    if (tKey === 'compliance_audit') {
      return keepValid([
        { chartId: 'cmp-pass-trend', chartType: 'Line', xAxisColumn: 'Check_Date', yAxisColumn: 'Pass_Rate', aggregation: 'mean', title: 'Average Pass Rate Over Time' },
        { chartId: 'cmp-incidents-zone', chartType: 'Bar', xAxisColumn: 'Facility_Zone', yAxisColumn: 'Incidents_Flagged', aggregation: 'sum', title: 'Flagged Incidents by Facility Zone' },
        { chartId: 'cmp-resp-type', chartType: 'Bar', xAxisColumn: 'Check_Type', yAxisColumn: 'Response_Time_Sec', aggregation: 'mean', title: 'Average Response Time (s) by Check Type' },
        { chartId: 'cmp-status-share', chartType: 'Donut Ring Chart', xAxisColumn: 'Compliance_Status', yAxisColumn: 'Compliance_Status', aggregation: 'count', title: 'Audit Share by Compliance Status' },
        { chartId: 'cmp-conf-trend', chartType: 'Smooth Area', xAxisColumn: 'Check_Date', yAxisColumn: 'Scanning_Confidence', aggregation: 'mean', title: 'Scanning Confidence Over Time' },
        { chartId: 'cmp-conf-pass', chartType: 'Scatter-Heatmap Grid', xAxisColumn: 'Scanning_Confidence', yAxisColumn: 'Pass_Rate', aggregation: 'none', title: 'Scanning Confidence vs Pass Rate' },
      ]);
    }
    if (tKey === 'productivity_time') {
      return keepValid([
        { chartId: 'prd-hours-trend', chartType: 'Smooth Area', xAxisColumn: 'Date', yAxisColumn: 'Study_Hours', aggregation: 'sum', title: 'Study Hours Over Time' },
        { chartId: 'prd-tasks-subject', chartType: 'Bar', xAxisColumn: 'Subject_Area', yAxisColumn: 'Tasks_Completed', aggregation: 'sum', title: 'Tasks Completed by Subject Area' },
        { chartId: 'prd-focus-mode', chartType: 'Bar', xAxisColumn: 'Study_Mode', yAxisColumn: 'Focus_Score', aggregation: 'mean', title: 'Average Focus Score by Study Mode' },
        { chartId: 'prd-priority-share', chartType: 'Donut Ring Chart', xAxisColumn: 'Priority_Level', yAxisColumn: 'Priority_Level', aggregation: 'count', title: 'Sessions by Priority Level' },
        { chartId: 'prd-velocity-trend', chartType: 'Line', xAxisColumn: 'Date', yAxisColumn: 'Velocity_Index', aggregation: 'mean', title: 'Velocity Index Over Time' },
        { chartId: 'prd-hours-focus', chartType: 'Scatter-Heatmap Grid', xAxisColumn: 'Study_Hours', yAxisColumn: 'Focus_Score', aggregation: 'none', title: 'Study Hours vs Focus Score' },
      ]);
    }
    return [];
  };

  const getInitialConfigs = (key: string, columns: string[], colMeta?: Record<string, any>): CustomChartConfig[] => {
    const bp = getTemplateBlueprint(key, columns);
    if (bp.length >= 5) return bp;
    return planDefaultCharts(columns, colMeta || activeDataset?.health_report?.columns || {});
  };

  const templateKey = useMemo(() => {
    if (activeTemplateId) {
      const id = activeTemplateId.toLowerCase().trim();
      if (id === 'productivity_time' || id.includes('student') || id.includes('productivity') || id.includes('deadline')) return 'productivity_time';
      if (id === 'operations_logistics' || id.includes('delivery') || id.includes('quick_bit') || id.includes('operations') || id.includes('logistics')) return 'operations_logistics';
      if (id === 'compliance_audit' || id.includes('security') || id.includes('auditor') || id.includes('compliance') || id.includes('governance') || id.includes('audit')) return 'compliance_audit';
      if (id === 'commercial_revenue' || id.includes('revenue') || id.includes('commercial') || id.includes('retail')) return 'commercial_revenue';
    }
    if (activeTemplateName) {
      const name = activeTemplateName.toLowerCase();
      if (name.includes('student') || name.includes('productivity') || name.includes('deadline_shoot') || name.includes('productivity_time')) return 'productivity_time';
      if (name.includes('delivery') || name.includes('quick_bit') || name.includes('operations') || name.includes('logistics')) return 'operations_logistics';
      if (name.includes('security') || name.includes('auditor') || name.includes('compliance') || name.includes('governance') || name.includes('audit')) return 'compliance_audit';
      if (name.includes('revenue') || name.includes('commercial') || name.includes('retail') || name.includes('commercial_revenue')) return 'commercial_revenue';
    }
    return 'custom';
  }, [activeTemplateId, activeTemplateName]);

  const [chartConfigs, setChartConfigs] = useState<CustomChartConfig[]>([]);
  const [selectedChartId, setSelectedChartId] = useState<string | null>(null);
  const [isFlyoutOpen, setIsFlyoutOpen] = useState(false);

  const editingConfig = useMemo(() => {
    return chartConfigs.find(c => c.chartId === selectedChartId) || null;
  }, [chartConfigs, selectedChartId]);

  // Sync / hydrate chartConfigs strictly validated against active dataset schema
  useEffect(() => {
    if (activeWorkspaceId && activeDataset && allColumns.length > 0) {
      const key = `dashboard_layout_ws_${activeWorkspaceId}`;
      const saved = localStorage.getItem(key);
      let parsedConfigs: CustomChartConfig[] = [];
      if (saved) {
        try {
          const parsed = JSON.parse(saved);
          if (parsed && typeof parsed === 'object' && Array.isArray(parsed.configs) && parsed.configs.length > 0) {
            parsedConfigs = parsed.configs;
          }
        } catch (e) {}
      }

      const isStaleOrLegacy =
        parsedConfigs.length === 0 ||
        parsedConfigs.some((c) => {
          if (!c.xAxisColumn || !c.yAxisColumn) return true;
          if (!allColumns.includes(c.xAxisColumn) || !allColumns.includes(c.yAxisColumn)) return true;
          if (String(c.chartId || '').startsWith('fallback-') || String(c.chartId || '').startsWith('prod-')) return true;
          if (String(c.title || '').startsWith('Custom Plot ')) return true;
          if (c.chartType !== 'Donut Ring Chart' && isIdColumn(c.yAxisColumn)) return true;
          return false;
        });

      if (!isStaleOrLegacy) {
        setChartConfigs(parsedConfigs);
      } else {
        const defaults = getInitialConfigs(templateKey, allColumns, activeDataset.health_report?.columns);
        setChartConfigs(defaults);
        localStorage.setItem(key, JSON.stringify({
          templateKey,
          datasetUuid: activeDataset.uuid,
          configs: defaults
        }));
      }
    }
  }, [activeWorkspaceId, activeDataset?.uuid, templateKey, allColumns]);

  const handleConfigUpdate = (chartId: string, updatedFields: Partial<CustomChartConfig>) => {
    const updatedConfigs = chartConfigs.map(c => {
      if (c.chartId === chartId) {
        return { ...c, ...updatedFields };
      }
      return c;
    });
    setChartConfigs(updatedConfigs);
    if (activeWorkspaceId && templateKey) {
      const key = `dashboard_layout_ws_${activeWorkspaceId}`;
      localStorage.setItem(key, JSON.stringify({
        templateKey,
        configs: updatedConfigs
      }));
    }
  };


  const totalCol = getColByNames(['total_revenue', 'total', 'sales', 'amount'], numCols[0] || '');
  const profitCol = getColByNames(['gross_income', 'gross income', 'profit'], numCols.find(c => c !== totalCol) || '');
  const taxCol = getColByNames(['tax_5', 'tax 5%', 'tax', 'vat'], numCols.find(c => c !== totalCol && c !== profitCol) || '');

  // Handle explicit user dataset selection changes and initialize standard widgets
  const handleDatasetSelectChange = (uuid: string, isExplicitUserAction: boolean = false) => {
    setSelectedDatasetUuid(uuid);
    
    const selected = datasets.find((d) => d.uuid === uuid);
    
    if (selected && activeWorkspaceId) {
      const templateStr = selected.template_key || 'custom';
      const cols = selected.health_report?.columns ? Object.keys(selected.health_report.columns) : [];
      const templateName = TEMPLATE_LABELS[templateStr] || 'Custom Dataset';
      
      setActiveTemplateId(templateStr);
      setActiveTemplateName(templateName);
      localStorage.setItem(`active_layout_name_ws_${activeWorkspaceId}`, templateName);
      
      const defaults = getInitialConfigs(templateStr, cols, selected.health_report?.columns);
      const matchedTemplateLayout = {
        templateKey: templateStr,
        datasetUuid: uuid,
        configs: defaults
      };
      
      localStorage.setItem(`dashboard_layout_ws_${activeWorkspaceId}`, JSON.stringify(matchedTemplateLayout));
      setChartConfigs(defaults);
      setWidgets([]);
      setSelectedWidgetId(null);
    } else {
      setWidgets([]);
      setSelectedWidgetId(null);
      if (isExplicitUserAction && activeWorkspaceId) {
        setActiveTemplateName(null);
        setActiveTemplateId(null);
        localStorage.removeItem(`active_layout_name_ws_${activeWorkspaceId}`);
        localStorage.removeItem(`dashboard_layout_ws_${activeWorkspaceId}`);
      }
    }
  };

  const toggleFilter = (column: string, value: any) => {
    if (activeFilter && activeFilter.column === column && activeFilter.value === value) {
      setActiveFilter(null);
      setActiveBranchFilter(null);
    } else {
      setActiveFilter({ column, value });
      setActiveBranchFilter(String(value));
    }
  };

  // Cross-filtered records
  const filteredRecords = useMemo(() => {
    if (!activeFilter) return records;
    return records.filter(row => String(row[activeFilter.column]) === String(activeFilter.value));
  }, [records, activeFilter]);

  const branchColName = useMemo(() => {
    if (records.length === 0) return 'Branch';
    const keys = Object.keys(records[0]);
    return keys.find(k => k.toLowerCase() === 'branch' || k.toLowerCase().includes('branch') || k.toLowerCase() === 'city') || keys[0] || 'branch';
  }, [records]);

  const filteredData = useMemo(() => {
    if (!activeBranchFilter) return records;
    return records.filter(item => String(item[branchColName]) === activeBranchFilter);
  }, [records, activeBranchFilter, branchColName]);

  const computeAdjustedSum = (colName: string): number | null => {
    if (!colName || filteredData.length === 0) return null;
    let foundNumeric = false;
    let sum = 0;
    for (const item of filteredData) {
      const raw = item?.[colName];
      if (raw === null || raw === undefined || raw === '') continue;
      const num = Number(raw);
      if (!Number.isNaN(num)) {
        foundNumeric = true;
        sum += num;
      }
    }
    if (!foundNumeric) return null;
    return round2(sum);
  };

  const totalSalesValue = useMemo(() => computeAdjustedSum(totalCol), [filteredData, totalCol]);
  const grossProfitValue = useMemo(() => computeAdjustedSum(profitCol), [filteredData, profitCol]);
  const totalTaxValue = useMemo(() => computeAdjustedSum(taxCol), [filteredData, taxCol]);

  // Widget interaction update handlers (persisted to backend API for saved widgets)
  const persistWidgetPatch = (id: string, patch: Record<string, any>) => {
    if (!canEditData || !activeWorkspaceId) return;
    const target = widgets.find((w) => w.id === id);
    if (!target?.uuid) return;
    axios.put(`/api/v1/widgets/${target.uuid}`, patch, {
      headers: { 'X-Workspace-ID': String(activeWorkspaceId) },
    }).catch((err) => console.error('Failed to persist widget update:', err));
  };

  const removeWidget = (id: string) => {
    const target = widgets.find((w) => w.id === id);
    setWidgets(widgets.filter((w) => w.id !== id));
    if (selectedWidgetId === id) {
      setSelectedWidgetId(null);
    }
    if (target?.uuid && canEditData && activeWorkspaceId) {
      axios.delete(`/api/v1/widgets/${target.uuid}`, {
        headers: { 'X-Workspace-ID': String(activeWorkspaceId) },
      }).catch((err) => console.error('Failed to delete persisted widget:', err));
    }
  };

  const updateWidgetType = (id: string, type: string) => {
    setWidgets(widgets.map((w) => (w.id === id ? { ...w, type } : w)));
    persistWidgetPatch(id, { type });
  };

  const updateWidgetPalette = (id: string, colorPalette: string) => {
    setWidgets(widgets.map((w) => (w.id === id ? { ...w, colorPalette } : w)));
    persistWidgetPatch(id, { colorPalette });
  };

  const updateWidgetColumns = (id: string, xAxisColumn: string, yAxisColumn: string) => {
    setWidgets(widgets.map((w) => (w.id === id ? { ...w, xAxisColumn, yAxisColumn, xAxisKey: xAxisColumn, yAxisKey: yAxisColumn } : w)));
    persistWidgetPatch(id, { xAxisColumn, yAxisColumn, xAxisKey: xAxisColumn, yAxisKey: yAxisColumn });
  };

  const updateWidgetTitle = (id: string, title: string) => {
    const cleaned = title.replace(/^"+|"+$/g, '').trim();
    setWidgets(widgets.map((w) => (w.id === id ? { ...w, title: cleaned } : w)));
    persistWidgetPatch(id, { title: cleaned });
  };

  const updateWidgetPresentation = (id: string, key: 'showLabels' | 'showGrid' | 'smooth', val: boolean) => {
    setWidgets(widgets.map((w) => (w.id === id ? { ...w, [key]: val } : w)));
    persistWidgetPatch(id, { [key]: val });
  };

  const updateWidgetAggregation = (id: string, aggregation: 'sum' | 'mean' | 'count') => {
    const target = widgets.find((w) => w.id === id);
    const nextFiltersJson = encodeWidgetAggregation(aggregation, target?.filters_json);
    setWidgets(widgets.map((w) => (w.id === id ? { ...w, aggregation, filters_json: nextFiltersJson } : w)));
    persistWidgetPatch(id, { filters_json: nextFiltersJson });
  };

  const addCustomWidget = async () => {
    if (!canEditData || !activeWorkspaceId || !selectedDatasetUuid) return;
    const defaultY = numCols[0] || allColumns.find((c) => !isIdColumn(c)) || allColumns[0] || 'Value';
    const defaultX = catCols[0] || dtCols[0] || allColumns.find((c) => !isIdColumn(c) && c !== defaultY) || allColumns[0] || 'Row';
    const defaultAgg: 'sum' | 'mean' | 'count' = numCols.includes(defaultY) ? 'sum' : 'count';
    const aggTitle = defaultAgg === 'sum' ? 'Total' : 'Count';
    const payload = {
      title: `${aggTitle} ${humanizeColumnName(defaultY)} by ${humanizeColumnName(defaultX)}`,
      type: 'bar',
      xAxisColumn: defaultX,
      yAxisColumn: defaultY,
      xAxisKey: defaultX,
      yAxisKey: defaultY,
      showLabels: true,
      showGrid: true,
      smooth: false,
      colorPalette: 'emerald',
      dataset_uuid: selectedDatasetUuid,
      filters_json: encodeWidgetAggregation(defaultAgg),
      layout_order: widgets.length,
    };
    try {
      const res = await axios.post('/api/v1/widgets/', payload, {
        headers: { 'X-Workspace-ID': String(activeWorkspaceId) },
      });
      const created: Widget = { ...payload, aggregation: defaultAgg, id: res.data.uuid, uuid: res.data.uuid };
      setWidgets((prev) => [...prev, created]);
      setSelectedWidgetId(created.id);
      setSelectedChartId(null);
      setIsSidebarOpen(true);
    } catch (err) {
      console.error('Failed to persist new widget:', err);
      alert('Failed to save widget. Check your workspace role and connection.');
    }
  };

  // 1. Fully guarded aggregation helper (with 2-decimal precision and explicit aggregation)
  const getAggregatedChartData = (
    rawData: any[] | null | undefined,
    xAxisKey: string | null | undefined,
    yAxisKey: string | null | undefined,
    chartType: string = '',
    explicitAggregation?: 'sum' | 'mean' | 'count' | 'none'
  ): any[] => {
    if (!rawData || !Array.isArray(rawData) || rawData.length === 0 || !xAxisKey || !yAxisKey) {
      return [];
    }

    try {
      const isDateX = dtCols.includes(xAxisKey) || xAxisKey === dateCol;
      if (explicitAggregation === 'none') {
        return rawData
          .filter((row) => row && row[xAxisKey] !== null && row[xAxisKey] !== undefined && row[yAxisKey] !== null && row[yAxisKey] !== undefined)
          .slice(0, 500)
          .map((row, idx) => {
            const xv = isDateX ? String(row[xAxisKey]).slice(0, 10) : row[xAxisKey];
            const yNum = Number(row[yAxisKey]);
            const xNum = Number(row[xAxisKey]);
            return {
              name: String(xv),
              [xAxisKey]: Number.isNaN(xNum) ? xv : round2(xNum),
              [yAxisKey]: Number.isNaN(yNum) ? row[yAxisKey] : round2(yNum),
              value: Number.isNaN(yNum) ? 0 : round2(yNum),
              x: Number.isNaN(xNum) ? idx + 1 : round2(xNum),
              y: Number.isNaN(yNum) ? 0 : round2(yNum),
              subject: String(xv).slice(0, 12),
              A: Number.isNaN(yNum) ? 0 : round2(yNum),
              name_treemap: String(xv).slice(0, 12),
              size: Number.isNaN(yNum) ? 1 : Math.abs(round2(yNum)),
            };
          });
      }

      const acc: Record<string, { total: number; count: number; rowCount: number }> = {};

      rawData.forEach((row) => {
        if (!row) return;
        const rawKey = row[xAxisKey];
        const keyStr =
          rawKey !== undefined && rawKey !== null && rawKey !== ''
            ? isDateX
              ? String(rawKey).slice(0, 10)
              : String(rawKey)
            : '(Missing)';
        if (!acc[keyStr]) {
          acc[keyStr] = { total: 0, count: 0, rowCount: 0 };
        }
        acc[keyStr].rowCount += 1;
        const rawVal = row[yAxisKey];
        if (rawVal === undefined || rawVal === null || rawVal === '') return;
        const val = typeof rawVal === 'number' ? rawVal : parseFloat(String(rawVal));
        if (Number.isNaN(val)) return;
        acc[keyStr].total += val;
        acc[keyStr].count += 1;
      });

      const isDiscrete =
        String(chartType).toLowerCase().includes('bar') ||
        String(chartType).toLowerCase().includes('pie') ||
        String(chartType).toLowerCase().includes('donut') ||
        String(chartType).toLowerCase().includes('funnel');

      const aggMode: 'sum' | 'mean' | 'count' =
        explicitAggregation || (isDiscrete ? 'sum' : 'mean');

      const formatted = Object.keys(acc).map((key, idx) => {
        const record = acc[key];
        const rawVal =
          aggMode === 'count'
            ? record.rowCount
            : aggMode === 'mean'
            ? record.count > 0
              ? record.total / record.count
              : 0
            : record.total;
        const val = round2(rawVal);

        return {
          name: key,
          [xAxisKey]: key,
          [yAxisKey]: val,
          total: round2(record.total),
          count: record.rowCount,
          value: val,
          x: idx + 1,
          y: val,
          subject: key.slice(0, 12),
          A: val,
          name_treemap: key.slice(0, 14),
          size: Math.abs(val),
        };
      });

      if (isDateX) {
        return formatted
          .sort((a, b) => new Date(a.name).getTime() - new Date(b.name).getTime())
          .slice(0, 60);
      }
      return formatted.sort((a, b) => b.value - a.value);
    } catch {
      return [];
    }
  };

  // 2. Guarded component wrapper helper
  const getWidgetData = (widget: any) => {
    if (!widget || !widget.xAxisKey || !widget.yAxisKey) {
      return [];
    }

    let recordsToAggregate = dashboardFilter ? visibleData : records;
    if (activeFilter && activeFilter.column !== widget.xAxisKey) {
      recordsToAggregate = filteredRecords;
    }
    const baseData = getAggregatedChartData(
      recordsToAggregate,
      widget.xAxisKey,
      widget.yAxisKey,
      widget.type,
      widget.type === 'scatter' ? 'none' : (widget.aggregation || parseWidgetAggregation(widget.filters_json))
    );

    // Overlay forecasting if active
    if (forecastActive && widget.xAxisColumn === dateCol && forecastProjection.length > 0) {
      const forecastPoints = [];
      for (let i = 0; i < forecastProjection.length; i++) {
        forecastPoints.push({
          name: `P+${i + 1}`,
          [widget.xAxisKey]: `P+${i + 1}`,
          [widget.yAxisKey]: forecastProjection[i],
          'Forecast Projection': forecastProjection[i],
          'What-If Baseline': forecastWhatIf[i] || forecastProjection[i],
          value: forecastProjection[i],
          isForecast: true
        });
      }
      return [...baseData, ...forecastPoints];
    }
    return baseData;
  };

  // Render method targeting generic widgets
  const renderWidgetContent = (widget: Widget) => {
    const data = getWidgetData(widget);
    const palette = PALETTES[widget.colorPalette] || PALETTES.blue;
    const mainColor = palette[0];
    const gridColor = widget.showGrid ? "rgba(0,0,0,0.06)" : "transparent";
    const lineType = widget.smooth ? "monotone" : "linear";

    const isDimmed = (entryName: string) => {
      return activeFilter && activeFilter.column === widget.xAxisColumn && String(activeFilter.value) !== String(entryName);
    };

    switch (String(widget.type).toLowerCase()) {
      case 'area':
        return (
          <ResponsiveContainer width="100%" height="100%">
            <AreaChart data={data}>
              <defs>
                <linearGradient id={`areaGrad_${widget.id}`} x1="0" y1="0" x2="0" y2="1">
                  <stop offset="5%" stopColor={mainColor} stopOpacity={0.2} />
                  <stop offset="95%" stopColor={mainColor} stopOpacity={0} />
                </linearGradient>
              </defs>
              <CartesianGrid strokeDasharray="3 3" stroke={gridColor} />
              <XAxis dataKey="name" stroke="#64748b" fontSize={9} tickLine={false} />
              <YAxis stroke="#64748b" fontSize={9} tickLine={false} tickFormatter={formatChartValue} />
              <Tooltip formatter={(value: any, name: any) => [formatChartValue(value), name]} contentStyle={{ backgroundColor: '#fff', borderColor: '#e2e8f0', color: '#0f172a', fontSize: 11 }} />
              <Legend wrapperStyle={{ fontSize: 11 }} />
              <Area
                type={lineType}
                name={widget.yAxisColumn}
                dataKey="value"
                stroke={mainColor}
                fillOpacity={1}
                fill={`url(#areaGrad_${widget.id})`}
                strokeWidth={2}
                onClick={(entry: any) => {
                  if (entry && entry.activePayload) {
                    toggleFilter(widget.xAxisColumn, entry.activeLabel);
                  }
                }}
              >
                {widget.showLabels && <LabelList dataKey="value" formatter={formatChartValue} position="top" fill="#64748b" fontSize={8} />}
              </Area>
              {forecastActive && widget.xAxisColumn === dateCol && (
                <>
                  <Area
                    type={lineType}
                    name="Forecast Projection"
                    dataKey="Forecast Projection"
                    stroke="#10b981"
                    fill="rgba(16, 185, 129, 0.1)"
                    strokeWidth={2}
                    strokeDasharray="4 4"
                  />
                  <Area
                    type={lineType}
                    name="What-If Baseline"
                    dataKey="What-If Baseline"
                    stroke="#fbbf24"
                    fill="rgba(251, 191, 36, 0.1)"
                    strokeWidth={2}
                    strokeDasharray="4 4"
                  />
                </>
              )}
            </AreaChart>
          </ResponsiveContainer>
        );
      case 'bar':
        return (
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={data}>
              <CartesianGrid strokeDasharray="3 3" stroke={gridColor} />
              <XAxis dataKey="name" stroke="#64748b" fontSize={9} tickLine={false} />
              <YAxis stroke="#64748b" fontSize={9} tickLine={false} tickFormatter={formatChartValue} />
              <Tooltip formatter={(value: any, name: any) => [formatChartValue(value), name]} contentStyle={{ backgroundColor: '#fff', borderColor: '#e2e8f0', color: '#0f172a', fontSize: 11 }} />
              <Legend wrapperStyle={{ fontSize: 11 }} />
              <Bar
                dataKey="value"
                fill={mainColor}
                name={widget.yAxisColumn}
                radius={[4, 4, 0, 0]}
                onClick={(entry) => toggleFilter(widget.xAxisColumn, entry.name)}
              >
                {widget.showLabels && <LabelList dataKey="value" formatter={formatChartValue} position="top" fill="#64748b" fontSize={8} />}
                {data.map((entry, index) => (
                  <Cell
                    key={`cell-${index}`}
                    fill={palette[index % palette.length]}
                    opacity={isDimmed(entry.name) ? 0.35 : 1}
                    className="cursor-pointer hover:opacity-80 transition-opacity"
                  />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        );
      case 'line':
        return (
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={data}>
              <CartesianGrid strokeDasharray="3 3" stroke={gridColor} />
              <XAxis dataKey="name" stroke="#64748b" fontSize={9} tickLine={false} />
              <YAxis stroke="#64748b" fontSize={9} tickLine={false} tickFormatter={formatChartValue} />
              <Tooltip formatter={(value: any, name: any) => [formatChartValue(value), name]} contentStyle={{ backgroundColor: '#fff', borderColor: '#e2e8f0', color: '#0f172a', fontSize: 11 }} />
              <Legend wrapperStyle={{ fontSize: 11 }} />
              <Line
                type={lineType}
                name={widget.yAxisColumn}
                dataKey="value"
                stroke={mainColor}
                strokeWidth={2}
                onClick={(entry: any) => {
                  if (entry && entry.activePayload) {
                    toggleFilter(widget.xAxisColumn, entry.activeLabel);
                  }
                }}
              >
                {widget.showLabels && <LabelList dataKey="value" formatter={formatChartValue} position="top" fill="#64748b" fontSize={8} />}
              </Line>
              {forecastActive && widget.xAxisColumn === dateCol && (
                <>
                  <Line
                    type={lineType}
                    name="Forecast Projection"
                    dataKey="Forecast Projection"
                    stroke="#10b981"
                    strokeWidth={2}
                    strokeDasharray="4 4"
                  />
                  <Line
                    type={lineType}
                    name="What-If Baseline"
                    dataKey="What-If Baseline"
                    stroke="#fbbf24"
                    strokeWidth={2}
                    strokeDasharray="4 4"
                  />
                </>
              )}
            </LineChart>
          </ResponsiveContainer>
        );
      case 'pie':
      case 'donut':
        const isDonut = String(widget.type).toLowerCase() === 'donut';
        return (
          <ResponsiveContainer width="100%" height="100%">
            <PieChart>
              <Pie
                data={data}
                cx="50%"
                cy="50%"
                innerRadius={isDonut ? 60 : 0}
                outerRadius={80}
                paddingAngle={4}
                dataKey="value"
                onClick={(entry) => toggleFilter(widget.xAxisColumn, entry.name)}
              >
                {data.map((entry, index) => (
                  <Cell
                    key={`cell-${index}`}
                    fill={palette[index % palette.length]}
                    opacity={isDimmed(entry.name) ? 0.35 : 1}
                    className="cursor-pointer hover:opacity-80 transition-opacity"
                  />
                ))}
              </Pie>
              <Tooltip formatter={(value: any, name: any) => [formatChartValue(value), name]} contentStyle={{ backgroundColor: '#fff', borderColor: '#e2e8f0', color: '#0f172a', fontSize: 11 }} />
              <Legend wrapperStyle={{ fontSize: 11 }} />
            </PieChart>
          </ResponsiveContainer>
        );
      case 'scatter':
        return (
          <ResponsiveContainer width="100%" height="100%">
            <ScatterChart margin={{ top: 10, right: 10, bottom: 10, left: 10 }}>
              <CartesianGrid stroke={gridColor} />
              <XAxis type="number" dataKey="x" name={widget.xAxisColumn} stroke="#64748b" fontSize={9} tickLine={false} tickFormatter={formatChartValue} />
              <YAxis type="number" dataKey="y" name={widget.yAxisColumn} stroke="#64748b" fontSize={9} tickLine={false} tickFormatter={formatChartValue} />
              <Tooltip formatter={(value: any, name: any) => [formatChartValue(value), name]} cursor={{ strokeDasharray: '3 3' }} contentStyle={{ backgroundColor: '#fff', borderColor: '#e2e8f0', color: '#0f172a', fontSize: 11 }} />
              <Legend wrapperStyle={{ fontSize: 11 }} />
              <Scatter name={`${widget.xAxisColumn} vs ${widget.yAxisColumn}`} data={data} fill={mainColor} />
            </ScatterChart>
          </ResponsiveContainer>
        );
      case 'composed':
        return (
          <ResponsiveContainer width="100%" height="100%">
            <ComposedChart data={data}>
              <CartesianGrid strokeDasharray="3 3" stroke={gridColor} />
              <XAxis dataKey="name" stroke="#64748b" fontSize={8} tickLine={false} />
              <YAxis stroke={mainColor} fontSize={9} tickLine={false} tickFormatter={formatChartValue} />
              <Tooltip formatter={(value: any, name: any) => [formatChartValue(value), name]} contentStyle={{ backgroundColor: '#fff', borderColor: '#e2e8f0', color: '#0f172a', fontSize: 11 }} />
              <Legend wrapperStyle={{ fontSize: 10 }} />
              <Bar
                dataKey="value"
                fill={mainColor}
                name={widget.yAxisColumn}
                barSize={20}
                radius={[4, 4, 0, 0]}
                onClick={(entry) => toggleFilter(widget.xAxisColumn, entry.name)}
              >
                {data.map((entry, index) => (
                  <Cell
                    key={`cell-${index}`}
                    opacity={isDimmed(entry.name) ? 0.35 : 1}
                    className="cursor-pointer hover:opacity-80"
                  />
                ))}
              </Bar>
              <Line type={lineType} dataKey="value" stroke="#10b981" strokeWidth={2} name={`${widget.yAxisColumn} (trend)`} dot={{ r: 2 }} />
            </ComposedChart>
          </ResponsiveContainer>
        );
      case 'radar':
        return (
          <ResponsiveContainer width="100%" height="100%">
            <RadarChart cx="50%" cy="50%" outerRadius="80%" data={data}>
              <PolarGrid stroke={gridColor} />
              <PolarAngleAxis dataKey="subject" stroke="#64748b" fontSize={8} />
              <PolarRadiusAxis stroke="#64748b" fontSize={8} />
              <Radar name={widget.yAxisColumn} dataKey="A" stroke={mainColor} fill={mainColor} fillOpacity={0.6} />
              <Tooltip contentStyle={{ backgroundColor: '#fff', borderColor: '#e2e8f0', color: '#0f172a', fontSize: 11 }} />
            </RadarChart>
          </ResponsiveContainer>
        );
      case 'radialbar':
        return (
          <ResponsiveContainer width="100%" height="100%">
            <RadialBarChart cx="50%" cy="50%" innerRadius="10%" outerRadius="80%" barSize={10} data={data.slice(0, 6)}>
              <RadialBar
                label={{ position: 'insideStart', fill: '#fff', fontSize: 8 }}
                background
                dataKey="value"
              >
                {data.slice(0, 6).map((entry, index) => (
                  <Cell
                    key={`cell-${index}`}
                    fill={palette[index % palette.length]}
                    opacity={isDimmed(entry.name) ? 0.35 : 1}
                  />
                ))}
              </RadialBar>
              <Legend iconSize={10} layout="vertical" verticalAlign="middle" wrapperStyle={{ fontSize: 10 }} />
              <Tooltip contentStyle={{ backgroundColor: '#fff', borderColor: '#e2e8f0', color: '#0f172a', fontSize: 11 }} />
            </RadialBarChart>
          </ResponsiveContainer>
        );
      case 'treemap':
        const treemapData = data.map(item => ({
          name: item.name_treemap,
          size: item.size
        }));
        return (
          <ResponsiveContainer width="100%" height="100%">
            <Treemap
              data={treemapData}
              dataKey="size"
              aspectRatio={4 / 3}
              stroke="#fff"
              fill={mainColor}
            >
              <Tooltip contentStyle={{ backgroundColor: '#fff', borderColor: '#e2e8f0', color: '#0f172a', fontSize: 11 }} />
            </Treemap>
          </ResponsiveContainer>
        );
      case 'funnel':
        const funnelData = data.slice(0, 5).map(item => ({
          value: item.value,
          name: item.name,
          fill: palette[0]
        }));
        return (
          <ResponsiveContainer width="100%" height="100%">
            <FunnelChart>
              <Tooltip contentStyle={{ backgroundColor: '#fff', borderColor: '#e2e8f0', color: '#0f172a', fontSize: 11 }} />
              <Funnel
                dataKey="value"
                data={funnelData}
                isAnimationActive
              >
                {funnelData.map((entry, index) => (
                  <Cell
                    key={`cell-${index}`}
                    fill={palette[index % palette.length]}
                    opacity={isDimmed(entry.name) ? 0.35 : 1}
                  />
                ))}
              </Funnel>
            </FunnelChart>
          </ResponsiveContainer>
        );
      case 'barstacked':
        return (
          <div className="flex flex-col items-center justify-center h-full w-full bg-slate-50 rounded-xl p-4 border border-slate-200 text-center text-xs text-slate-500">
            Stacked bar requires a second series column. Select Clustered Bar or another single-metric view.
          </div>
        );
      case 'linestepped':
        return (
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={data}>
              <CartesianGrid strokeDasharray="3 3" stroke={gridColor} />
              <XAxis dataKey="name" stroke="#64748b" fontSize={9} tickLine={false} />
              <YAxis stroke="#64748b" fontSize={9} tickLine={false} />
              <Tooltip contentStyle={{ backgroundColor: '#fff', borderColor: '#e2e8f0', color: '#0f172a', fontSize: 11 }} />
              <Legend wrapperStyle={{ fontSize: 11 }} />
              <Line type="step" name={widget.yAxisColumn} dataKey="value" stroke={mainColor} strokeWidth={2} />
            </LineChart>
          </ResponsiveContainer>
        );
      case 'areaspline':
        return (
          <ResponsiveContainer width="100%" height="100%">
            <AreaChart data={data}>
              <CartesianGrid strokeDasharray="3 3" stroke={gridColor} />
              <XAxis dataKey="name" stroke="#64748b" fontSize={9} tickLine={false} />
              <YAxis stroke="#64748b" fontSize={9} tickLine={false} />
              <Tooltip contentStyle={{ backgroundColor: '#fff', borderColor: '#e2e8f0', color: '#0f172a', fontSize: 11 }} />
              <Legend wrapperStyle={{ fontSize: 11 }} />
              <Area type="monotone" name={widget.yAxisColumn} dataKey="value" stroke={mainColor} fill={mainColor} fillOpacity={0.2} strokeWidth={2} />
            </AreaChart>
          </ResponsiveContainer>
        );
      case 'kagitrend':
        return (
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={data}>
              <CartesianGrid strokeDasharray="3 3" stroke={gridColor} />
              <XAxis dataKey="name" stroke="#64748b" fontSize={9} tickLine={false} />
              <YAxis stroke="#64748b" fontSize={9} tickLine={false} />
              <Tooltip contentStyle={{ backgroundColor: '#fff', borderColor: '#e2e8f0', color: '#0f172a', fontSize: 11 }} />
              <Line type="stepAfter" name="Kagi Directional Trend" dataKey="value" stroke={mainColor} strokeWidth={3} dot={false} />
            </LineChart>
          </ResponsiveContainer>
        );
      case 'waterfall':
        return (
          <div className="flex flex-col items-center justify-center h-full w-full bg-slate-50 rounded-xl p-4 border border-slate-200 text-center text-xs text-slate-500">
            Waterfall chart requires explicit delta/variance columns. Select Bar or Line to view actual values.
          </div>
        );
      case 'card':
        const sum = data.reduce((acc, curr) => acc + (Number((curr as any)[widget.yAxisColumn]) || 0), 0);
        const avg = data.length > 0 ? Math.round(sum / data.length) : 0;
        return (
          <div className="flex flex-col items-center justify-center h-full w-full bg-slate-50 rounded-xl p-4 border border-slate-200 text-center">
            <span className="text-[10px] uppercase tracking-wider text-slate-400 font-bold mb-1">
              Average {widget.yAxisColumn}
            </span>
            <span className="text-3xl font-black text-brand-teal tracking-tight">
              {avg.toLocaleString()}
            </span>
            <span className="text-[9px] text-slate-500 mt-2">
              Sum: {sum.toLocaleString()} | Rows: {data.length}
            </span>
          </div>
        );
      default:
        return <div className="text-center text-xs text-slate-500 py-10">Unsupported Chart View</div>;
    }
  };

  const renderWidgetHeader = (widget: Widget) => (
      <div className="flex items-center justify-between border-b border-slate-100 pb-2.5 mb-4">
        <h4 className="text-xs font-bold text-slate-900 tracking-tight">{widget.title}</h4>
        {canEditData && (
          <div className="flex items-center space-x-2.5">
            <button
              onClick={() => removeWidget(widget.id)}
              className="text-slate-400 hover:text-rose-500 transition-colors cursor-pointer"
              title="Remove Widget"
            >
              <Trash className="h-3.5 w-3.5" />
            </button>
          </div>
        )}
      </div>
    );

  const selectedWidget = widgets.find(w => w.id === selectedWidgetId);

  const customWidgets = widgets.filter(
    (w) => !['branch', 'product_line', 'timeline', 'city'].includes(w.id)
  );

  // Conversational NLQ Submit Handler (reuses grounded helper, guards duplicates)
  const handleNlpQuerySubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!nlpQuery.trim() || !selectedDatasetUuid || !activeWorkspaceId || nlpLoading) return;
    const currentQuery = nlpQuery.trim();
    setNlpQuery('');
    await triggerNlpQueryDirectly(currentQuery);
  };

  const handleGenerateDatasetSummary = async (forceRefresh: boolean = false) => {
    if (!selectedDatasetUuid || !activeWorkspaceId || aiSummaryLoading) return;
    setAiSummaryLoading(true);
    try {
      const res = await axios.get(`/api/v1/datasets/${selectedDatasetUuid}/ai-summary`, {
        params: { force_refresh: forceRefresh },
        headers: { 'X-Workspace-ID': String(activeWorkspaceId) },
      });
      setAiSummary(res.data?.summary || null);
      setAiSummarySource(res.data?.source === 'deterministic' ? 'deterministic' : 'ai');
      setAiSummaryLimitations(res.data?.limitations || []);
      setAiStructuredInsights(res.data?.structured_insights || null);
    } catch (err: any) {
      setAiSummary(err?.response?.data?.detail || 'Summary service is currently unavailable.');
      setAiSummarySource(null);
      setAiSummaryLimitations([]);
      setAiStructuredInsights(null);
    } finally {
      setAiSummaryLoading(false);
    }
  };
  const handleGeneratePptx = async () => {
    if (!selectedDatasetUuid || !activeWorkspaceId) return;
    
    const selectedList = Object.entries(pptxSections)
      .filter(([_, checked]) => checked)
      .map(([name]) => name);

    if (selectedList.length === 0) {
      alert("Please select at least one slide section to generate the report.");
      return;
    }

    setPptxGenerating(true);
    try {
      const response = await axios.post('/api/v1/reports/generate-presentation', {
        selected_sections: selectedList
      }, {
        headers: { 'X-Workspace-ID': activeWorkspaceId },
        responseType: 'blob'
      });

      const blob = new Blob([response.data], {
        type: 'application/vnd.openxmlformats-officedocument.presentationml.presentation'
      });
      const link = document.createElement('a');
      link.href = window.URL.createObjectURL(blob);
      link.download = `Executive_Presentation_${activeWorkspaceId}.pptx`;
      document.body.appendChild(link);
      link.click();
      document.body.removeChild(link);
      
      setShowPptxModal(false);
    } catch (err: any) {
      console.error('Presentation compilation failed:', err);
      alert('Error compiling PowerPoint presentation deck: ' + (err.message || 'Server error.'));
    } finally {
      setPptxGenerating(false);
    }
  };

  const handleDownloadPdf = async () => {
    if (!selectedDatasetUuid) return;
    try {
      const response = await axios.post('/api/v1/reports/generate', {
        dataset_uuid: selectedDatasetUuid,
        title: `Analytics Report - ${activeDataset?.filename || 'Dataset'}`,
        custom_notes: "Generated from the Datalyze AI Analytics Dashboard."
      }, {
        responseType: 'blob'
      });
      const contentType = String(response.headers['content-type'] || 'application/pdf');
      const fileExtension = contentType.includes('text/html') ? 'html' : 'pdf';
      const blob = new Blob([response.data], { type: contentType });
      const downloadUrl = window.URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = downloadUrl;
      link.setAttribute('download', `dataset_report_${selectedDatasetUuid}.${fileExtension}`);
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.URL.revokeObjectURL(downloadUrl);
    } catch (err) {
      console.error('Failed to download report:', err);
      alert('Failed to generate report PDF. Ensure report engine service is active.');
    }
  };

  const handleDownloadCSV = async () => {
    if (!activeDataset) return;
    try {
      await downloadDatasetFile(activeDataset.uuid, activeDataset.filename);
    } catch (err: any) {
      console.error('Failed to download dataset file:', err);
      alert('Failed to download dataset file: ' + (err?.message || 'Server error.'));
    }
  };

  const handleConfirmInteractiveExport = async () => {
    if (!activeDataset || !activeWorkspaceId || interactiveExporting) return;
    setInteractiveExporting(true);
    setInteractiveExportStatus(null);
    try {
      const response = await axios.post(
        '/api/v1/dashboard/export-interactive-html',
        {
          dataset_uuid: activeDataset.uuid,
          chart_overrides: chartConfigs.length > 0 ? chartConfigs : undefined,
          ai_insight_text: aiSummary || undefined,
          ai_insight_source: aiSummarySource || undefined,
          forecast_snapshot: wbForecastSnapshot || undefined,
          clustering_snapshot: wbClusteringSnapshot || undefined,
        },
        {
          headers: { 'X-Workspace-ID': String(activeWorkspaceId) },
          responseType: 'blob',
          timeout: 60000,
        }
      );
      const disposition = String(response.headers['content-disposition'] || '');
      const nameMatch = disposition.match(/filename="?([^";]+)"?/i);
      const stem = activeDataset.filename.replace(/\.[^.]+$/, '').replace(/[^A-Za-z0-9._-]+/g, '_') || 'dataset';
      const fallbackDate = new Date().toISOString().slice(0, 10);
      const filename = nameMatch?.[1] || `${stem}_dashboard_${fallbackDate}.html`;

      const blob = new Blob([response.data], { type: 'text/html;charset=utf-8' });
      const url = window.URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.setAttribute('download', filename);
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.URL.revokeObjectURL(url);

      setShowInteractiveExportModal(false);
      setInteractiveExportStatus({
        tone: 'success',
        message: `Exported portable interactive dashboard "${filename}". Open it directly in Chrome or Edge — works completely offline.`,
      });
    } catch (err: any) {
      let detail = 'Failed to export interactive dashboard.';
      if (err?.response?.data instanceof Blob) {
        try {
          const text = await err.response.data.text();
          const parsed = JSON.parse(text);
          if (parsed?.detail) detail = parsed.detail;
        } catch {}
      } else if (err?.response?.data?.detail) {
        detail = err.response.data.detail;
      } else if (err?.message) {
        detail = err.message;
      }
      setInteractiveExportStatus({ tone: 'error', message: detail });
    } finally {
      setInteractiveExporting(false);
    }
  };

  // Narratives are only fetched when explicitly requested (never auto-fired on every load)
  useEffect(() => {
    setNarratives({});
    setNarrativesLoading(false);
  }, [selectedDatasetUuid, activeWorkspaceId]);

  if (activeDataset && recordsLoading) {
    return (
      <div className="min-h-screen bg-slate-50 text-slate-800 p-6 flex items-center justify-center">
        <div className="flex flex-col items-center space-y-3 bg-white border border-slate-200 p-10 rounded-2xl shadow-sm text-center">
          <Loader2 className="h-8 w-8 text-brand-teal animate-spin" />
          <p className="text-sm font-medium text-slate-500">Loading dataset visual parameters...</p>
        </div>
      </div>
    );
  }

  if (activeDataset && (!records || records.length === 0)) {
    return (
      <div className="p-20 text-center bg-white border border-slate-200 rounded-2xl max-w-xl mx-auto mt-20 shadow-sm">
        <h2 className="text-xl font-bold text-red-600 text-center">Dataset Loaded But No Data Records Found</h2>
        <p className="text-slate-500 text-xs mt-2 text-center">Check the backend storage folder and network console for fetch errors.</p>
      </div>
    );
  }

  const renderNarrativeAnalysisCard = () => {
    if (!insightsVisible) return null;
    return (
      <div className="mt-4 border-t border-slate-100 pt-4 space-y-2">
        <h5 className="text-[10px] font-bold text-slate-500 uppercase tracking-wider flex items-center space-x-1.5">
          <span>🤖 AI Narrative Analysis</span>
        </h5>
        {narrativesLoading ? (
          <div className="space-y-1.5 animate-pulse">
            <div className="h-2.5 bg-slate-200 rounded w-full"></div>
            <div className="h-2.5 bg-slate-200 rounded w-5/6"></div>
          </div>
        ) : (
          <p className="text-[10px] text-slate-500 leading-relaxed font-sans">
            {narratives.general || "Executive intelligence summaries will display here when analysis completes."}
          </p>
        )}
      </div>
    );
  };

  const renderDynamicChart = (config: CustomChartConfig) => {
    if (!config) return null;
    const { chartType, xAxisColumn, yAxisColumn, aggregation } = config;
    const isDateX = dtCols.includes(xAxisColumn) || xAxisColumn === dateCol;
    const isNumX = numCols.includes(xAxisColumn) || (allColumns.includes(xAxisColumn) && activeDataset?.health_report?.columns?.[xAxisColumn]?.inferred_type === 'numeric');
    const isNumY = numCols.includes(yAxisColumn) || (allColumns.includes(yAxisColumn) && activeDataset?.health_report?.columns?.[yAxisColumn]?.inferred_type === 'numeric');

    const effectiveAgg: 'sum' | 'mean' | 'count' | 'none' =
      aggregation ||
      (chartType === 'Scatter-Heatmap Grid' || chartType === 'Interactive Tabular Grid Matrix'
        ? 'none'
        : chartType === 'Donut Ring Chart' && !isNumY
        ? 'count'
        : chartType === 'Line' || chartType === 'Smooth Area' || chartType === 'Area'
        ? 'sum'
        : isNumY
        ? 'sum'
        : 'count');

    const chartData = getAggregatedChartData(
      visibleData,
      xAxisColumn,
      yAxisColumn,
      chartType,
      effectiveAgg
    );

    if (!chartData || chartData.length === 0) {
      return (
        <div className="flex flex-col items-center justify-center h-full w-full bg-slate-50 border border-dashed border-slate-200 rounded-xl p-4 text-center text-xs text-slate-500">
          No compatible data available for <strong>{humanizeColumnName(yAxisColumn)}</strong> by <strong>{humanizeColumnName(xAxisColumn)}</strong>.
        </div>
      );
    }

    const aggLabel =
      effectiveAgg === 'mean'
        ? `Avg ${humanizeColumnName(yAxisColumn)}`
        : effectiveAgg === 'count'
        ? 'Count'
        : effectiveAgg === 'sum'
        ? formatTotalLabel(yAxisColumn)
        : humanizeColumnName(yAxisColumn);

    switch (chartType) {
      case 'Radial Speedometer Gauge':
        return (
          <ResponsiveContainer width="100%" height="100%">
            <RadialBarChart
              cx="50%"
              cy="50%"
              innerRadius="25%"
              outerRadius="80%"
              barSize={12}
              data={chartData.slice(0, 6)}
            >
              <RadialBar dataKey="value" name={aggLabel}>
                {chartData.slice(0, 6).map((_, idx) => (
                  <Cell key={idx} fill={DISTINCT_SERIES_COLORS[idx % DISTINCT_SERIES_COLORS.length]} />
                ))}
              </RadialBar>
              <Legend iconSize={10} layout="vertical" verticalAlign="middle" align="right" wrapperStyle={{ fontSize: 10 }} />
              <Tooltip formatter={(val: any) => [formatChartValue(val), aggLabel]} />
            </RadialBarChart>
          </ResponsiveContainer>
        );
      case 'Bar':
        return (
          <ResponsiveContainer width="100%" height="100%">
            <BarChart
              data={chartData.slice(0, 20)}
              margin={{ top: 8, right: 8, bottom: 16, left: 4 }}
              onClick={(state) => {
                if (state && state.activeLabel) {
                  setDashboardFilter({ key: xAxisColumn, value: state.activeLabel });
                }
              }}
            >
              <CartesianGrid strokeDasharray="3 3" stroke="#f1f5f9" />
              <XAxis
                dataKey="name"
                stroke="#64748b"
                fontSize={10}
                tickLine={false}
                interval={0}
                angle={chartData.length > 6 ? -25 : 0}
                textAnchor={chartData.length > 6 ? 'end' : 'middle'}
              />
              <YAxis stroke="#64748b" fontSize={10} tickLine={false} tickFormatter={formatChartValue} />
              <Tooltip
                formatter={(val: any) => [formatChartValue(val), aggLabel]}
                contentStyle={{ backgroundColor: '#fff', borderColor: '#e2e8f0', borderRadius: 8, fontSize: 11 }}
              />
              <Bar dataKey="value" name={aggLabel} radius={[4, 4, 0, 0]}>
                {chartData.slice(0, 20).map((_, idx) => (
                  <Cell key={idx} fill={DISTINCT_SERIES_COLORS[idx % DISTINCT_SERIES_COLORS.length]} />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        );
      case 'Line':
        return (
          <ResponsiveContainer width="100%" height="100%">
            <LineChart
              data={chartData}
              margin={{ top: 8, right: 12, bottom: 12, left: 4 }}
              onClick={(state) => {
                if (state && state.activeLabel && !isDateX) {
                  setDashboardFilter({ key: xAxisColumn, value: state.activeLabel });
                }
              }}
            >
              <CartesianGrid strokeDasharray="3 3" stroke="#f1f5f9" />
              <XAxis dataKey="name" stroke="#64748b" fontSize={9} tickLine={false} />
              <YAxis stroke="#64748b" fontSize={10} tickLine={false} tickFormatter={formatChartValue} />
              <Tooltip
                formatter={(val: any) => [formatChartValue(val), aggLabel]}
                contentStyle={{ backgroundColor: '#fff', borderColor: '#e2e8f0', borderRadius: 8, fontSize: 11 }}
              />
              <Line type="monotone" dataKey="value" name={aggLabel} stroke="#059669" strokeWidth={2} dot={{ r: 2.5 }} />
            </LineChart>
          </ResponsiveContainer>
        );
      case 'Area':
      case 'Smooth Area':
        return (
          <ResponsiveContainer width="100%" height="100%">
            <AreaChart data={chartData} margin={{ top: 8, right: 12, bottom: 12, left: 4 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#f1f5f9" />
              <XAxis dataKey="name" stroke="#64748b" fontSize={9} tickLine={false} />
              <YAxis stroke="#64748b" fontSize={10} tickLine={false} tickFormatter={formatChartValue} />
              <Tooltip
                formatter={(val: any) => [formatChartValue(val), aggLabel]}
                contentStyle={{ backgroundColor: '#fff', borderColor: '#e2e8f0', borderRadius: 8, fontSize: 11 }}
              />
              <Area type="monotone" dataKey="value" name={aggLabel} stroke="#0D9488" fill="#10B981" fillOpacity={0.2} strokeWidth={2} />
            </AreaChart>
          </ResponsiveContainer>
        );
      case 'Donut Ring Chart':
        return (
          <ResponsiveContainer width="100%" height="100%">
            <PieChart>
              <Pie
                data={chartData.slice(0, 10)}
                dataKey="value"
                nameKey="name"
                cx="50%"
                cy="50%"
                innerRadius={50}
                outerRadius={78}
                paddingAngle={3}
                onClick={(entry) => {
                  if (entry && entry.name) {
                    setDashboardFilter({ key: xAxisColumn, value: entry.name });
                  }
                }}
              >
                {chartData.slice(0, 10).map((_, idx) => (
                  <Cell key={`cell-${idx}`} fill={DISTINCT_SERIES_COLORS[idx % DISTINCT_SERIES_COLORS.length]} />
                ))}
              </Pie>
              <Tooltip
                formatter={(val: any) => [formatChartValue(val), aggLabel]}
                contentStyle={{ backgroundColor: '#fff', borderColor: '#e2e8f0', borderRadius: 8, fontSize: 11 }}
              />
              <Legend wrapperStyle={{ fontSize: 10 }} />
            </PieChart>
          </ResponsiveContainer>
        );
      case 'Scatter-Heatmap Grid':
        return (
          <ResponsiveContainer width="100%" height="100%">
            <ScatterChart margin={{ top: 12, right: 16, bottom: 16, left: 6 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#f1f5f9" />
              <XAxis
                type={isNumX ? 'number' : 'category'}
                dataKey={isNumX ? 'x' : 'name'}
                name={humanizeColumnName(xAxisColumn)}
                stroke="#64748b"
                fontSize={10}
                tickFormatter={isNumX ? formatChartValue : undefined}
              />
              <YAxis
                type="number"
                dataKey="y"
                name={humanizeColumnName(yAxisColumn)}
                stroke="#64748b"
                fontSize={10}
                tickFormatter={formatChartValue}
              />
              <Tooltip
                cursor={{ strokeDasharray: '3 3' }}
                formatter={(val: any, name: any) => [formatChartValue(val), name]}
                contentStyle={{ backgroundColor: '#fff', borderColor: '#e2e8f0', borderRadius: 8, fontSize: 11 }}
              />
              <Scatter
                name={`${humanizeColumnName(xAxisColumn)} vs ${humanizeColumnName(yAxisColumn)}`}
                data={chartData}
                fill="#0D9488"
                fillOpacity={0.75}
              />
            </ScatterChart>
          </ResponsiveContainer>
        );
      case 'Radar Cluster Web':
        return (
          <ResponsiveContainer width="100%" height="100%">
            <RadarChart cx="50%" cy="50%" outerRadius="75%" data={chartData.slice(0, 8)}>
              <PolarGrid stroke="#e2e8f0" />
              <PolarAngleAxis dataKey="name" stroke="#64748b" fontSize={9} />
              <PolarRadiusAxis stroke="#64748b" fontSize={8} tickFormatter={formatChartValue} />
              <Radar name={aggLabel} dataKey="value" stroke="#059669" fill="#10B981" fillOpacity={0.45} />
              <Tooltip formatter={(val: any) => [formatChartValue(val), aggLabel]} />
            </RadarChart>
          </ResponsiveContainer>
        );
      case 'Interactive Tabular Grid Matrix':
        return (
          <div className="overflow-x-auto border border-slate-200 rounded-xl max-h-[250px] overflow-y-auto w-full">
            <table className="w-full text-left border-collapse text-xs">
              <thead className="bg-slate-50 text-slate-500 uppercase sticky top-0 z-10 font-bold border-b border-slate-200">
                <tr>
                  <th className="p-2.5 bg-slate-50">{humanizeColumnName(xAxisColumn)}</th>
                  <th className="p-2.5 bg-slate-50">{aggLabel}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 text-slate-700">
                {chartData.slice(0, 20).map((row, idx) => (
                  <tr
                    key={idx}
                    onClick={() => setDashboardFilter({ key: xAxisColumn, value: row.name })}
                    className="hover:bg-slate-50 transition-colors cursor-pointer"
                  >
                    <td className="p-2.5 font-semibold text-slate-900">{row.name}</td>
                    <td className="p-2.5 tabular-nums">{formatChartValue(row.value)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        );
      default:
        return (
          <div className="text-xs text-slate-500 bg-slate-50 rounded-xl p-4">
            Unsupported chart style. Select another style from the visualization editor.
          </div>
        );
    }
  };

  const renderChartCard = (index: number) => {
    const config = chartConfigs[index];
    if (!config) return null;
    const { chartId, chartType, xAxisColumn, yAxisColumn } = config;

    return (
      <div 
        key={chartId}
        onClick={() => setSelectedChartId(chartId)}
        className={`bg-white p-6 rounded-2xl border shadow-sm min-h-[380px] flex flex-col justify-between relative group transition-all duration-300 cursor-pointer ${
          selectedChartId === chartId 
            ? 'border-2 border-brand-teal ring-2 ring-brand-teal/15 bg-slate-50/20 shadow-md' 
            : 'border-slate-200 hover:border-brand-teal/40'
        }`}
      >
        {/* Settings gear icon wrapped in button */}
        <button 
          type="button"
          onClick={(e) => {
            e.stopPropagation();
            setSelectedChartId(chartId);
            setIsFlyoutOpen(true);
          }}
          className="absolute top-4 right-4 p-1.5 text-slate-400 hover:text-brand-teal bg-slate-50 hover:bg-slate-100 rounded-lg opacity-0 group-hover:opacity-100 transition-opacity cursor-pointer z-10 no-export flex items-center justify-center border border-slate-200"
          title="Customize Visualization Layout"
        >
          <svg xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24" strokeWidth={2} stroke="currentColor" className="w-4 h-4">
            <path strokeLinecap="round" strokeLinejoin="round" d="M9.594 3.94c.09-.542.56-.94 1.11-.94h2.593c.55 0 1.02.398 1.11.94l.213 1.281c.063.374.313.686.645.87.074.04.147.083.22.127.325.196.72.257 1.075.124l1.217-.456a1.125 1.125 0 0 1 1.37.49l1.296 2.247a1.125 1.125 0 0 1-.26 1.43l-1.003.828c-.293.241-.438.613-.43.992a7.723 7.723 0 0 1 0 .255c-.008.378.137.75.43.991l1.004.827c.424.35.534.955.26 1.43l-1.298 2.247a1.125 1.125 0 0 1-1.369.491l-1.217-.456c-.355-.133-.75-.072-1.076.124a6.47 6.47 0 0 1-.22.128c-.331.183-.581.495-.644.869l-.213 1.281c-.09.543-.56.94-1.11.94h-2.594c-.55 0-1.019-.398-1.11-.94l-.213-1.281c-.062-.374-.312-.686-.644-.87a6.52 6.52 0 0 1-.22-.127c-.325-.196-.72-.257-1.076-.124l-1.217.456a1.125 1.125 0 0 1-1.369-.49l-1.297-2.247a1.125 1.125 0 0 1 .26-1.43l1.004-.827c.292-.24.437-.613.43-.991a6.932 6.932 0 0 1 0-.255c.007-.38-.138-.751-.43-.992l-1.004-.827a1.125 1.125 0 0 1-.26-1.43l1.297-2.247a1.125 1.125 0 0 1 1.37-.491l1.216.456c.356.133.751.072 1.076-.124.072-.044.146-.086.22-.128.332-.183.582-.495.644-.869l.214-1.28Z" />
            <path strokeLinecap="round" strokeLinejoin="round" d="M15 12a3 3 0 1 1-6 0 3 3 0 0 1 6 0Z" />
          </svg>
        </button>

        <div>
          {/* Typographic click targets */}
          <div className="flex items-center justify-between mb-4 border-b border-slate-100 pb-2">
            <h3 
              onClick={() => {
                setSelectedChartId(chartId);
                setIsFlyoutOpen(true);
              }}
              className="text-xs font-bold text-slate-800 uppercase tracking-wider flex items-center space-x-1.5 cursor-pointer hover:text-brand-teal hover:opacity-80 transition-all select-none"
            >
              <span className="h-2 w-2 rounded-full bg-brand-teal animate-pulse"></span>
              <span>{config.title || `${chartType} Visualization`}</span>
            </h3>

            {/* X and Y Axis click interactive buttons */}
            <div className="flex items-center space-x-3 text-[10px] text-slate-400 font-medium">
              <button
                type="button"
                onClick={() => {
                  setSelectedChartId(chartId);
                  setIsFlyoutOpen(true);
                }}
                className="hover:text-brand-teal hover:bg-slate-100 px-1.5 py-0.5 rounded cursor-pointer transition-colors"
                title="Change X-Axis"
              >
                X: <span className="font-bold text-slate-600">{xAxisColumn}</span>
              </button>
              <button
                type="button"
                onClick={() => {
                  setSelectedChartId(chartId);
                  setIsFlyoutOpen(true);
                }}
                className="hover:text-brand-teal hover:bg-slate-100 px-1.5 py-0.5 rounded cursor-pointer transition-colors"
                title="Change Y-Axis"
              >
                Y: <span className="font-bold text-slate-600">{yAxisColumn}</span>
              </button>
            </div>
          </div>

          <div className="h-64 flex items-center justify-center">
            {renderDynamicChart(config)}
          </div>
        </div>

        {renderNarrativeAnalysisCard()}
      </div>
    );
  };

  return (
    <div id="dashboard-reporting-canvas" className="min-h-screen bg-slate-50 text-slate-800 p-6 space-y-6 pb-20 font-sans">
      
      {/* What Changed While You Were Away briefing banner */}
      {showDigestBanner && digestItems.length > 0 && (
        <div className="bg-[#ECFDF5] border border-[#A7F3D0] text-[#065F46] rounded-xl px-5 py-4 mb-4 shadow-sm relative flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4 font-sans no-export">
          <div className="space-y-1.5 flex-1">
            <h4 className="text-xs font-bold uppercase tracking-wider flex items-center space-x-1.5 text-[#065F46] font-sans">
              <span>What Changed Since Your Last Visit</span>
            </h4>
            <ul className="space-y-1 list-none pl-0">
              {digestItems.map((item, idx) => (
                <li key={idx} className="text-xs text-[#047857] flex items-center space-x-1.5 font-medium font-sans">
                  <span className="w-1.5 h-1.5 bg-[#059669] rounded-full flex-shrink-0"></span>
                  <span>{item.text}</span>
                </li>
              ))}
            </ul>
            <div className="pt-1.5">
              <button 
                onClick={() => navigate('/insights')}
                className="text-[11px] text-[#059669] hover:text-[#047857] font-bold underline transition-colors cursor-pointer"
              >
                View Full Workspace Activity
              </button>
            </div>
          </div>
          <button 
            onClick={() => setShowDigestBanner(false)}
            className="self-start sm:self-center px-2.5 py-1 bg-white border border-[#A7F3D0] hover:bg-emerald-50 text-[#065F46] rounded-lg text-[10px] font-bold transition-all cursor-pointer font-sans"
          >
            Dismiss
          </button>
        </div>
      )}

      {/* Top Header Analytics banner */}
      <div className="flex flex-col lg:flex-row justify-between items-start lg:items-center gap-4 bg-white border border-slate-200 p-5 rounded-2xl shadow-sm">
        <div className="min-w-0">
          <h1 className="text-2xl font-bold text-slate-900 tracking-tight flex items-center flex-wrap gap-2">
            <span>Analytics Dashboard</span>
            {activeDataset?.template_key && (
              <span className="bg-amber-50 text-amber-700 border border-amber-200 px-2 py-0.5 rounded-full text-[10px] font-bold uppercase tracking-wider">
                Sample Dataset
              </span>
            )}
          </h1>
          <p className="text-xs text-slate-500 mt-1 flex items-center flex-wrap gap-2">
            <span>Interactive metrics, charts, and cross-filtering for your selected dataset</span>
            {activeDataset && recordsMeta.totalRows > 0 && (
              <span className={`px-2 py-0.5 rounded font-semibold ${recordsMeta.isTruncated ? 'bg-amber-100 text-amber-800' : 'bg-emerald-50 text-emerald-700'}`}>
                {recordsMeta.isTruncated
                  ? `Preview: ${recordsMeta.returnedRows.toLocaleString()} of ${recordsMeta.totalRows.toLocaleString()} rows`
                  : `Full dataset: ${recordsMeta.totalRows.toLocaleString()} rows`}
              </span>
            )}
          </p>
        </div>

        {/* Dynamic selector & download buttons */}
        <div className="flex items-center flex-wrap gap-3 w-full lg:w-auto min-w-0">
          <div className="flex items-center gap-2 min-w-0 max-w-full">
            <span className="text-xs font-bold text-slate-500 shrink-0">Workspace Dataset:</span>
            <select
              value={selectedDatasetUuid}
              onChange={(e) => handleDatasetSelectChange(e.target.value, true)}
              title={activeDataset ? activeDataset.filename : 'Select a dataset'}
              className="bg-white border border-slate-300 text-xs text-brand-teal font-bold rounded-lg px-3 py-2.5 focus:outline-none focus:border-brand-teal transition-all shadow-sm cursor-pointer max-w-[260px] sm:max-w-[340px] truncate"
            >
              <option value="">-- Select Dataset --</option>
              {datasets.map((d) => {
                const versionTag = d.filename.toLowerCase().startsWith('healed_') ? 'Cleaned' : 'Original';
                const rowsTag = typeof d.row_count === 'number' ? ` · ${d.row_count.toLocaleString()} rows` : '';
                const sampleTag = d.template_key ? ' · Sample' : '';
                const label = TEMPLATE_LABELS[d.template_key || ''] || '';
                return (
                  <option key={d.uuid} value={d.uuid} title={`${d.filename} (${versionTag}${rowsTag}${sampleTag})`}>
                    {d.filename} [{versionTag}{rowsTag}{sampleTag}]{label ? ` — ${label}` : ''}
                  </option>
                );
              })}
            </select>
          </div>

          {activeDataset && (
            <div className="flex flex-wrap items-center gap-2 no-export">
              <button
                type="button"
                onClick={() => {
                  setInteractiveExportStatus(null);
                  setShowInteractiveExportModal(true);
                }}
                disabled={interactiveExporting}
                className="flex items-center space-x-1.5 px-3.5 py-2.5 bg-[#059669] hover:bg-[#047857] disabled:opacity-60 text-white font-bold text-xs rounded-lg transition-all shadow-sm cursor-pointer"
                title="Download a self-contained offline Power BI-style interactive HTML dashboard"
              >
                {interactiveExporting ? <Loader2 className="h-4 w-4 animate-spin" /> : <Download className="h-4 w-4" />}
                <span>Download Interactive Dashboard</span>
              </button>
              <button
                type="button"
                onClick={handleDownloadPdf}
                className="flex items-center space-x-1.5 px-3.5 py-2.5 bg-white border border-slate-300 hover:bg-slate-50 text-slate-700 font-bold text-xs rounded-lg transition-all shadow-sm cursor-pointer"
                title="Download Health Report PDF"
              >
                <Download className="h-4 w-4" />
                <span>Download Health PDF</span>
              </button>
              <button
                type="button"
                onClick={handleDownloadCSV}
                className="flex items-center space-x-1.5 px-3.5 py-2.5 bg-[#0D9488] hover:bg-[#0F766E] text-white font-bold text-xs rounded-lg transition-all shadow-sm cursor-pointer"
                title={`Download immutable ${activeDataset.filename.toLowerCase().startsWith('healed_') ? 'cleaned' : 'original'} dataset file`}
              >
                <Download className="h-4 w-4" />
                <span>
                  Download {activeDataset.filename.toLowerCase().startsWith('healed_') ? 'Cleaned' : 'Original'}
                  {getFileExtLabel(activeDataset.filename) ? ` (${getFileExtLabel(activeDataset.filename)})` : ''}
                </span>
              </button>
            </div>
          )}
        </div>
      </div>

      {interactiveExportStatus && (
        <div
          role={interactiveExportStatus.tone === 'error' ? 'alert' : 'status'}
          className={`rounded-xl px-4 py-3 text-xs font-medium flex items-center justify-between gap-3 border no-export ${
            interactiveExportStatus.tone === 'success'
              ? 'bg-[#ECFDF5] border-[#A7F3D0] text-[#065F46]'
              : 'bg-rose-50 border-rose-200 text-rose-800'
          }`}
        >
          <span>{interactiveExportStatus.message}</span>
          <button
            type="button"
            onClick={() => setInteractiveExportStatus(null)}
            className="text-[11px] font-bold opacity-75 hover:opacity-100 cursor-pointer shrink-0"
          >
            Dismiss
          </button>
        </div>
      )}

      {!activeDataset ? (
        /* Welcome empty workspace screen */
        <div className="bg-white p-20 rounded-2xl border border-slate-200 text-center space-y-5 shadow-sm">
          <div className="mx-auto w-16 h-16 rounded-full bg-slate-100 flex items-center justify-center animate-pulse">
            <Database className="h-8 w-8 text-brand-teal" />
          </div>
          <div className="space-y-2">
            <h3 className="text-sm font-bold text-slate-800 tracking-tight text-center">
              Welcome to Datalyze Workspace
            </h3>
            <p className="text-xs text-slate-400 max-w-sm mx-auto leading-relaxed text-center">
              Welcome to Datalyze Workspace. Please select a processed dataset above to generate your custom analytics report.
            </p>
          </div>
        </div>
      ) : (
        <div className="space-y-8">
          {dashboardFilter && (
            <div className="bg-brand-teal/10 border border-brand-teal/30 text-brand-teal rounded-lg px-4 py-3 flex items-center justify-between font-sans text-xs animate-fadeIn">
              <div className="flex items-center space-x-2">
                <span className="font-bold flex items-center space-x-1">
                  <span className="w-2 h-2 bg-brand-teal rounded-full animate-ping"></span>
                  <span>Active Cross-Filter:</span>
                </span>
                <span className="bg-white border border-brand-teal/20 px-2 py-0.5 rounded text-slate-700 font-bold">
                  {dashboardFilter.key}
                </span>
                <span>=</span>
                <span className="bg-brand-teal text-white px-2 py-0.5 rounded font-black">
                  {String(dashboardFilter.value)}
                </span>
              </div>
              <button 
                type="button"
                onClick={() => setDashboardFilter(null)}
                className="text-brand-teal hover:text-brand-teal/80 hover:underline font-bold cursor-pointer bg-white px-2.5 py-1 border border-brand-teal/20 rounded-md transition-colors shadow-sm"
              >
                Clear Active Filter
              </button>
            </div>
          )}
          
          {/* KPI Summary Row (full-width, neutral icons for non-financial metrics, full readable labels) */}
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4 items-stretch">
            {[
              { key: 'sales' as const, col: totalCol, value: totalSalesValue, icon: isCurrencyColumn(totalCol) ? DollarSign : Activity },
              { key: 'profit' as const, col: profitCol, value: grossProfitValue, icon: isCurrencyColumn(profitCol) ? DollarSign : BarChart3 },
              { key: 'tax' as const, col: taxCol, value: totalTaxValue, icon: isCurrencyColumn(taxCol) ? DollarSign : Layers },
            ]
              .filter((item) => Boolean(item.col))
              .map(({ key, col, value, icon: Icon }) => {
                const defaultLabel = formatTotalLabel(col);
                return (
                  <div
                    key={key}
                    className="bg-white border border-[#E2E8F0] rounded-xl p-5 shadow-card flex flex-col justify-between min-w-0"
                  >
                    <div className="flex items-start gap-2">
                      <span className="p-1.5 rounded-lg bg-[#ECFDF5] text-[#059669] shrink-0">
                        <Icon className="h-4 w-4" />
                      </span>
                      <span className="text-xs font-semibold text-[#64748B] leading-snug break-words">
                        {kpiLabels[key] || defaultLabel}
                      </span>
                    </div>
                    <h3 className="text-2xl font-bold text-[#0F172A] tracking-tight tabular-nums mt-3">
                      {formatMetricValue(value, col)}
                    </h3>
                  </div>
                );
              })}

            {/* Dataset Status & Version Card */}
            <div className="bg-white border border-[#E2E8F0] rounded-xl p-5 shadow-card flex flex-col justify-between min-w-0">
              <div className="flex items-start gap-2">
                <span className="p-1.5 rounded-lg bg-slate-100 text-[#0D9488] shrink-0">
                  <Database className="h-4 w-4" />
                </span>
                <span className="text-xs font-semibold text-[#64748B] leading-snug">
                  Dataset Version &amp; Quality
                </span>
              </div>
              <div className="mt-3 flex items-baseline justify-between gap-2 flex-wrap">
                <h3 className="text-2xl font-bold text-[#0F172A] tabular-nums">
                  {(activeDataset.row_count ?? recordsMeta.totalRows ?? 0).toLocaleString()} rows
                </h3>
                <span
                  className={`text-[10px] font-bold uppercase px-2 py-0.5 rounded-full ${
                    activeDataset.filename.toLowerCase().startsWith('healed_')
                      ? 'bg-[#ECFDF5] text-[#059669]'
                      : 'bg-slate-100 text-slate-600'
                  }`}
                >
                  {activeDataset.filename.toLowerCase().startsWith('healed_') ? 'Cleaned' : 'Original'}
                  {typeof activeDataset.health_score === 'number' ? ` · ${activeDataset.health_score}/100` : ''}
                </span>
              </div>
            </div>
          </div>

          {/* Backend-Driven Statistical Analytics & ML Workbench */}
          {activeWorkspaceId && selectedDatasetUuid && (
            <AnalyticsWorkbench
              datasetUuid={selectedDatasetUuid}
              workspaceId={activeWorkspaceId}
              canEditData={canEditData}
              onForecastChange={setWbForecastSnapshot}
              onClusteringChange={setWbClusteringSnapshot}
            />
          )}

          {/* Active Cross Filter Indicator Banner */}
          {activeFilter && (
            <div className="bg-brand-teal/10 border border-brand-teal/20 text-brand-teal text-xs px-4 py-2.5 rounded-xl flex items-center justify-between shadow-sm animate-fadeIn">
              <div className="flex items-center space-x-2">
                <Filter className="h-4 w-4 animate-pulse" />
                <span>
                  Active Filter: <strong>{activeFilter.column}</strong> matches <strong>"{activeFilter.value}"</strong>
                </span>
              </div>
              <button
                onClick={() => {
                  setActiveFilter(null);
                  setActiveBranchFilter(null);
                }}
                className="bg-white border border-brand-teal/20 hover:bg-brand-teal hover:text-white px-2.5 py-1 rounded text-[10px] font-bold transition-all cursor-pointer"
              >
                Clear Filter [X]
              </button>
            </div>
          )}

          {recordsLoading ? (
            <div className="bg-white p-16 rounded-2xl border border-slate-200 flex flex-col items-center justify-center space-y-3 shadow-sm">
              <Loader2 className="h-8 w-8 text-brand-teal animate-spin" />
              <p className="text-xs text-slate-400">Loading dataset rows from cloud store...</p>
            </div>
          ) : (
            /* Side-by-Side Canvas + Visualizations Sidebar Panel */
            <div className="flex flex-col xl:flex-row gap-6 items-start relative">
              
              {/* Left/Center Area: Masonry grid reporting canvas */}
              <div className="flex-1 space-y-6 w-full transition-all duration-300 ease-in-out">
                <div className="flex flex-col md:flex-row md:items-center justify-between gap-3 border-b border-brand-border pb-3">
                  <h2 className="text-sm font-bold text-brand-teal uppercase tracking-wider flex items-center space-x-2">
                    <FileText className="h-4.5 w-4.5" />
                    <span>Data Analytics Report: {activeDataset.filename}</span>
                  </h2>
                  {canEditData && (
                    <button
                      type="button"
                      onClick={addCustomWidget}
                      className="inline-flex items-center space-x-1.5 bg-[#059669] hover:bg-[#047857] text-white font-bold text-xs px-3.5 py-2 rounded-lg shadow-sm transition-colors cursor-pointer no-export shrink-0"
                    >
                      <Plus className="h-4 w-4" />
                      <span>Add Custom Chart Widget</span>
                    </button>
                  )}
                </div>

                {/* Schema-Aware Dynamic Visualization Grid wrapped in ErrorBoundary */}
                <ErrorBoundary>
                  {chartConfigs.length > 0 ? (
                    <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
                      {chartConfigs.map((_, idx) => renderChartCard(idx))}
                    </div>
                  ) : (
                    <div className="bg-white border border-dashed border-slate-200 rounded-2xl p-10 text-center text-xs text-slate-500">
                      No automatic charts could be planned for this dataset schema. Use <strong>Add Custom Chart Widget</strong> to build a custom visualization.
                    </div>
                  )}
                </ErrorBoundary>

              {/* Persisted custom widgets rendered across all templates */}
              {customWidgets.length > 0 && (
                <div className="grid grid-cols-1 md:grid-cols-2 gap-6 mt-6">
                  {customWidgets.map((widget) => (
                    <div
                      key={widget.id}
                      onClick={() => setSelectedWidgetId(widget.id)}
                      className={`bg-white p-6 rounded-2xl flex flex-col justify-between min-h-[380px] cursor-pointer transition-all ${
                        selectedWidgetId === widget.id
                          ? 'border-2 border-brand-teal shadow-md bg-slate-50/20'
                          : 'border border-slate-200 hover:border-slate-350'
                      }`}
                    >
                      <div className="flex-1 flex flex-col justify-between">
                        {renderWidgetHeader(widget)}
                        <div className="h-60 relative w-full flex items-center justify-center">
                          {renderWidgetContent(widget)}
                        </div>
                      </div>
                      {renderNarrativeAnalysisCard()}
                    </div>
                  ))}
                </div>
              )}

              {/* Bottom Area: Interactive AI Query Terminal */}
              <div className="bg-slate-50 text-slate-800 font-mono p-6 rounded-2xl border border-slate-200 shadow-sm space-y-4 mt-6">
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 pb-2">
                  <div className="flex items-center space-x-2">
                    <div className="h-3 w-3 rounded-full bg-rose-500"></div>
                    <div className="h-3 w-3 rounded-full bg-amber-500"></div>
                    <div className="h-3 w-3 rounded-full bg-emerald-500"></div>
                    <span className="text-xs text-slate-500 font-semibold ml-2">DATALYZE AI ANALYST</span>
                    {activeDataset && (
                      <span className="text-[10px] font-sans bg-white border border-slate-200 text-slate-600 px-2 py-0.5 rounded">
                        Dataset: {activeDataset.filename}
                      </span>
                    )}
                  </div>
                  <div className="flex items-center space-x-2">
                    <button
                      type="button"
                      onClick={handleStartNewConversation}
                      disabled={nlpLoading}
                      className="text-[10px] font-sans font-bold px-2.5 py-0.5 bg-white border border-slate-200 hover:bg-slate-100 text-slate-600 rounded cursor-pointer disabled:opacity-50"
                    >
                      New Conversation
                    </button>
                    <span className={`text-[10px] px-2 py-0.5 rounded font-sans font-bold uppercase ${
                      aiEngineStatus === 'online'
                        ? 'bg-emerald-100 text-emerald-700'
                        : aiEngineStatus === 'checking'
                        ? 'bg-slate-200 text-slate-600'
                        : 'bg-amber-100 text-amber-800'
                    }`}>
                      AI: {aiEngineStatus}
                    </span>
                  </div>
                </div>

                {suggestedQuestions.length > 0 && (
                  <div className="flex flex-wrap gap-1.5 font-sans">
                    {suggestedQuestions.map((q, idx) => (
                      <button
                        key={idx}
                        type="button"
                        disabled={nlpLoading || !canEditData}
                        onClick={() => triggerNlpQueryDirectly(q)}
                        className="text-[10px] bg-white border border-slate-200 hover:border-brand-teal hover:text-brand-teal text-slate-600 px-2.5 py-1 rounded-full transition-colors cursor-pointer disabled:opacity-50"
                      >
                        {q}
                      </button>
                    ))}
                  </div>
                )}

                <div className="max-h-96 overflow-y-auto overflow-x-hidden space-y-4 text-xs pr-1 font-sans">
                  {messages.map((msg, idx) => {
                    const isUser = msg.sender === 'user';
                    const showChart =
                      Boolean(msg.chartType) &&
                      msg.chartType !== 'none' &&
                      Array.isArray(msg.chartData) &&
                      msg.chartData.length >= (msg.chartType === 'pie' ? 2 : 2);
                    return (
                      <div key={idx} className={`leading-relaxed break-words ${isUser ? 'bg-white border border-slate-200 rounded-xl px-3.5 py-2.5 text-slate-900 font-semibold' : 'bg-white border border-slate-200 rounded-xl p-3.5 text-slate-800 space-y-2.5'}`}>
                        {isUser ? (
                          <div className="flex items-start gap-2">
                            <span className="text-[#059669] font-extrabold shrink-0">You:</span>
                            <span className="break-words">{msg.text}</span>
                          </div>
                        ) : (
                          <>
                            <div className="space-y-1.5">
                              {msg.status === 'clarification' && (
                                <span className="inline-block text-[9px] font-bold uppercase tracking-wider px-2 py-0.5 rounded bg-amber-100 text-amber-800">
                                  Clarification Needed
                                </span>
                              )}
                              {msg.status === 'partial' && (
                                <span className="inline-block text-[9px] font-bold uppercase tracking-wider px-2 py-0.5 rounded bg-slate-100 text-slate-700">
                                  Deterministic Calculation
                                </span>
                              )}
                              {msg.status === 'error' && (
                                <span className="inline-block text-[9px] font-bold uppercase tracking-wider px-2 py-0.5 rounded bg-rose-100 text-rose-700">
                                  Error
                                </span>
                              )}
                              <SafeMarkdown content={msg.text} className={msg.status === 'error' ? 'text-rose-700 text-xs' : 'text-xs'} />
                            </div>

                            {msg.operation && (
                              <div className="font-sans text-[10px] text-slate-500 bg-slate-50 border border-slate-200 rounded-lg px-2.5 py-1.5 flex flex-wrap gap-x-3 gap-y-0.5">
                                <span>Op: <strong>{msg.operation}</strong></span>
                                {msg.selectedColumns && msg.selectedColumns.length > 0 && (
                                  <span>Columns: <strong>{msg.selectedColumns.join(', ')}</strong></span>
                                )}
                                {typeof msg.recordsAnalyzed === 'number' && msg.recordsAnalyzed > 0 && (
                                  <span>Rows: <strong>{msg.recordsAnalyzed.toLocaleString()}</strong>{msg.totalRows ? ` / ${msg.totalRows.toLocaleString()}` : ''}</span>
                                )}
                                {msg.appliedFilters && msg.appliedFilters.length > 0 && (
                                  <span>Filters: <strong>{msg.appliedFilters.length}</strong></span>
                                )}
                              </div>
                            )}

                            {msg.limitations && msg.limitations.length > 0 && (
                              <div className="font-sans text-[10px] text-amber-800 bg-amber-50 border border-amber-200 rounded px-2 py-1">
                                {msg.limitations.join(' ')}
                              </div>
                            )}

                            {msg.retryQuery && !nlpLoading && canEditData && (
                              <button
                                type="button"
                                onClick={() => triggerNlpQueryDirectly(msg.retryQuery!)}
                                className="font-sans text-[10px] font-bold text-[#059669] hover:underline cursor-pointer"
                              >
                                Retry Question
                              </button>
                            )}

                            {/* Render inline Recharts chart strictly when chartData has >= 2 meaningful points */}
                            {showChart && (
                              <div className="bg-slate-50 border border-slate-200 rounded-xl p-3 h-52 w-full mt-2 no-export font-sans">
                                <ResponsiveContainer width="100%" height="100%">
                                  {msg.chartType === 'bar' ? (
                                    <BarChart data={msg.chartData}>
                                      <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                                      <XAxis dataKey="category" tick={{ fontSize: 9 }} />
                                      <YAxis tick={{ fontSize: 9 }} tickFormatter={formatChartValue} />
                                      <Tooltip formatter={(val: any) => [formatChartValue(val), 'Value']} contentStyle={{ fontSize: 10, borderRadius: 8 }} />
                                      <Bar dataKey="value" fill="#0D9488" radius={[4, 4, 0, 0]} />
                                    </BarChart>
                                  ) : msg.chartType === 'line' ? (
                                    <LineChart data={msg.chartData}>
                                      <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                                      <XAxis dataKey="category" tick={{ fontSize: 9 }} />
                                      <YAxis tick={{ fontSize: 9 }} tickFormatter={formatChartValue} />
                                      <Tooltip formatter={(val: any) => [formatChartValue(val), 'Value']} contentStyle={{ fontSize: 10, borderRadius: 8 }} />
                                      <Line type="monotone" dataKey="value" stroke="#059669" strokeWidth={2} dot={{ r: 3 }} />
                                    </LineChart>
                                  ) : (
                                    <PieChart>
                                      <Pie
                                        data={msg.chartData}
                                        dataKey="value"
                                        nameKey="category"
                                        cx="50%"
                                        cy="50%"
                                        outerRadius={56}
                                        fill="#059669"
                                      >
                                        {(msg.chartData || []).map((_: any, i: number) => (
                                          <Cell key={i} fill={DISTINCT_SERIES_COLORS[i % DISTINCT_SERIES_COLORS.length]} />
                                        ))}
                                      </Pie>
                                      <Legend wrapperStyle={{ fontSize: 10 }} />
                                      <Tooltip formatter={(val: any) => [formatChartValue(val), 'Value']} contentStyle={{ fontSize: 10, borderRadius: 8 }} />
                                    </PieChart>
                                  )}
                                </ResponsiveContainer>
                              </div>
                            )}
                          </>
                        )}
                      </div>
                    );
                  })}
                  {nlpLoading && (
                    <div className="animate-pulse flex items-center space-x-2 text-slate-500">
                      <span className="h-1.5 w-1.5 rounded-full bg-brand-teal animate-ping"></span>
                      <span>Analyst Copilot is computing results...</span>
                    </div>
                  )}
                </div>

                {voiceNotice && (
                  <p className="font-sans text-[10px] text-amber-700 bg-amber-50 border border-amber-200 rounded px-2.5 py-1">
                    {voiceNotice}
                  </p>
                )}

                <form onSubmit={handleNlpQuerySubmit} className="flex gap-2 border-t border-slate-200 pt-3 items-center">
                  <span className="text-brand-teal font-bold shrink-0">$</span>
                  <input
                    type="text"
                    value={nlpQuery}
                    disabled={nlpLoading || !canEditData}
                    onChange={(e) => setNlpQuery(e.target.value)}
                    placeholder={canEditData ? "Ask questions about your active dataset columns..." : "Viewer role is read-only."}
                    className="flex-1 bg-transparent text-slate-900 placeholder-slate-400 focus:outline-none text-xs py-2 font-mono"
                  />
                  <button
                    type="button"
                    onClick={handleVoiceQueryClick}
                    disabled={nlpLoading || !canEditData || !isVoiceSupported}
                    className={`p-2 rounded transition-all cursor-pointer border border-transparent disabled:opacity-40 disabled:cursor-not-allowed ${
                      isRecording
                        ? 'bg-red-50 border-red-200 animate-pulse text-red-600'
                        : 'bg-slate-100 hover:bg-slate-200 text-slate-500 hover:text-slate-800'
                    }`}
                    title={isVoiceSupported ? "Voice Query" : "Voice input not supported in this browser"}
                  >
                    <Mic className="h-3.5 w-3.5" />
                  </button>
                  <button
                    type="submit"
                    disabled={nlpLoading || !nlpQuery.trim() || !canEditData}
                    className="px-4 py-2 bg-brand-teal hover:bg-brand-teal/90 disabled:bg-slate-200 disabled:text-slate-400 text-white font-bold text-xs rounded transition-all cursor-pointer font-sans"
                  >
                    Submit Query
                  </button>
                </form>
              </div>

                {/* Bottom Block: Structured Grounded Dataset Insight Summary */}
                <div className="bg-white border border-slate-200 p-5 rounded-2xl shadow-sm w-full space-y-4">
                  <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-3">
                    <div className="flex items-center space-x-2 text-[#059669]">
                      <Database className="h-4 w-4" />
                      <span className="text-xs font-bold uppercase tracking-wider text-slate-800">Dataset Insight Summary</span>
                      {aiSummarySource && (
                        <span className={`text-[9px] font-bold uppercase px-1.5 py-0.5 rounded ${aiSummarySource === 'ai' ? 'bg-emerald-100 text-emerald-700' : 'bg-amber-100 text-amber-800'}`}>
                          {aiSummarySource === 'ai' ? 'AI-Assisted' : 'Deterministic'}
                        </span>
                      )}
                    </div>
                    {canEditData && (
                      <button
                        type="button"
                        onClick={() => handleGenerateDatasetSummary(true)}
                        disabled={aiSummaryLoading}
                        className="px-3 py-1.5 bg-[#F8FAFC] border border-slate-200 hover:border-[#059669] text-[10px] font-bold text-slate-700 hover:text-[#059669] rounded-lg cursor-pointer disabled:opacity-50 transition-colors"
                      >
                        {aiSummaryLoading ? 'Generating...' : aiSummary ? 'Refresh Summary' : 'Generate Summary'}
                      </button>
                    )}
                  </div>

                  {aiSummaryLoading ? (
                    <div className="space-y-2 animate-pulse w-full">
                      <div className="h-3 bg-slate-200 rounded w-full"></div>
                      <div className="h-3 bg-slate-200 rounded w-5/6"></div>
                      <div className="h-3 bg-slate-200 rounded w-2/3"></div>
                    </div>
                  ) : aiSummary || aiStructuredInsights ? (
                    <div className="space-y-4">
                      {aiStructuredInsights && typeof aiStructuredInsights.rows === 'number' && (
                        <div className="flex flex-wrap gap-2 text-[11px]">
                          <span className="bg-slate-50 border border-slate-200 rounded-lg px-2.5 py-1 text-slate-700">
                            Rows: <strong>{Number(aiStructuredInsights.rows || 0).toLocaleString()}</strong>
                          </span>
                          <span className="bg-slate-50 border border-slate-200 rounded-lg px-2.5 py-1 text-slate-700">
                            Columns: <strong>{aiStructuredInsights.columns}</strong>
                          </span>
                          <span className="bg-emerald-50 border border-emerald-200 rounded-lg px-2.5 py-1 text-emerald-800">
                            Quality: <strong>{aiStructuredInsights.quality_score}/100</strong>
                          </span>
                        </div>
                      )}

                      {aiSummary && (
                        <div className="bg-[#F8FAFC] border border-slate-200 rounded-xl p-3.5 text-xs">
                          <SafeMarkdown content={aiSummary} />
                        </div>
                      )}

                      {aiStructuredInsights?.numeric_highlights?.length > 0 && (
                        <div className="space-y-1.5">
                          <h4 className="text-[10px] font-bold uppercase tracking-wider text-slate-500">Key Numeric Metrics</h4>
                          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2.5">
                            {aiStructuredInsights.numeric_highlights.map((m: any) => (
                              <div key={m.column} className="border border-slate-200 rounded-lg p-2.5 text-[11px] bg-white space-y-0.5">
                                <p className="font-bold text-slate-800">{humanizeColumnName(m.column)}</p>
                                <p className="text-slate-600 tabular-nums">Sum: <strong>{formatChartValue(m.sum)}</strong> · Avg: <strong>{formatChartValue(m.mean)}</strong></p>
                                <p className="text-[10px] text-slate-500 tabular-nums">Min: {formatChartValue(m.min)} · Max: {formatChartValue(m.max)}</p>
                              </div>
                            ))}
                          </div>
                        </div>
                      )}

                      {aiStructuredInsights?.category_highlights?.length > 0 && (
                        <div className="space-y-1.5">
                          <h4 className="text-[10px] font-bold uppercase tracking-wider text-slate-500">Category Comparisons</h4>
                          <ul className="list-disc pl-4 space-y-0.5 text-[11px] text-slate-700 bg-slate-50 border border-slate-200 rounded-lg p-3">
                            {aiStructuredInsights.category_highlights.map((item: string, idx: number) => (
                              <li key={idx}>{item}</li>
                            ))}
                          </ul>
                        </div>
                      )}

                      {aiStructuredInsights?.correlations?.length > 0 && (
                        <div className="space-y-1.5">
                          <h4 className="text-[10px] font-bold uppercase tracking-wider text-slate-500">Significant Correlations (Association ≠ Causation)</h4>
                          <div className="flex flex-wrap gap-2 text-[11px]">
                            {aiStructuredInsights.correlations.map((corr: any, idx: number) => (
                              <span key={idx} className="bg-teal-50 border border-teal-200 text-teal-900 px-2.5 py-1 rounded-lg">
                                {corr.description || (
                                  <>
                                    <strong>{humanizeColumnName(corr.col_a)}</strong> &amp; <strong>{humanizeColumnName(corr.col_b)}</strong>: r = <strong>{corr.r}</strong>
                                  </>
                                )}
                              </span>
                            ))}
                          </div>
                        </div>
                      )}

                      {aiStructuredInsights?.unusual_values?.length > 0 && (
                        <div className="space-y-1.5">
                          <h4 className="text-[10px] font-bold uppercase tracking-wider text-slate-500">Outliers &amp; Unusual Values (Preserved)</h4>
                          <ul className="list-disc pl-4 space-y-0.5 text-[11px] text-amber-800 bg-amber-50/70 border border-amber-200 rounded-lg p-3">
                            {aiStructuredInsights.unusual_values.map((item: string, idx: number) => (
                              <li key={idx}>{item}</li>
                            ))}
                          </ul>
                        </div>
                      )}

                      {aiStructuredInsights?.recommendations?.length > 0 && (
                        <div className="space-y-1.5">
                          <h4 className="text-[10px] font-bold uppercase tracking-wider text-slate-500">Recommended Next Steps</h4>
                          <ul className="list-disc pl-4 space-y-0.5 text-[11px] text-slate-700">
                            {aiStructuredInsights.recommendations.map((rec: string, idx: number) => (
                              <li key={idx}>{rec}</li>
                            ))}
                          </ul>
                        </div>
                      )}

                      {aiSummaryLimitations.length > 0 && (
                        <p className="text-[10px] text-slate-500 border-t border-slate-100 pt-2">
                          <strong>Limitations:</strong> {aiSummaryLimitations.join(' ')}
                        </p>
                      )}
                    </div>
                  ) : (
                    <p className="text-xs text-slate-500 leading-relaxed w-full">
                      Click <strong>Generate Summary</strong> to produce a structured summary from actual dataset metrics, correlations, category breakdowns, and unusual values.
                    </p>
                  )}
                </div>

            </div>

              {/* Right Area: Dedicated Visualizations & Data Fields Sidebar (Collapsible) */}
              <div className={`relative shrink-0 transition-all duration-300 ease-in-out ${
                isSidebarOpen ? 'w-full xl:w-80 opacity-100' : 'w-0 xl:w-0 opacity-0 pointer-events-none overflow-hidden border-none p-0 m-0'
              }`}>
                <div className="bg-white border border-slate-200 rounded-xl p-5 shadow-sm space-y-6">
                  {/* Collapse handle tab button on the inner edge */}
                  <button
                    onClick={() => setIsSidebarOpen(false)}
                    className="absolute -left-3.5 top-1/2 -translate-y-1/2 bg-white border border-slate-200 hover:border-slate-350 hover:bg-slate-50 rounded-full p-1.5 shadow-sm z-20 cursor-pointer text-slate-500 hover:text-slate-800 hidden xl:block"
                    title="Collapse Visualizations Panel"
                  >
                    <ChevronRight className="h-4 w-4" />
                  </button>

                  {/* Visualizations grid matrix */}
                  <div className="space-y-4">
                    <h3 className="text-xs font-bold text-slate-800 uppercase tracking-wider border-b border-slate-200 pb-2">
                      Visualizations
                    </h3>
                    <div className="grid grid-cols-4 gap-2">
                      {CHART_TYPES.map((ct) => {
                        const IconComponent = ct.icon;
                        let isSelected = false;
                        let isDisabled = true;
                        
                        if (!canEditData) {
                          isDisabled = true;
                        } else if (editingConfig) {
                          isSelected = mapStyleToIconName(editingConfig.chartType) === ct.name;
                          isDisabled = false;
                        } else if (selectedWidget) {
                          isSelected = selectedWidget.type === ct.name;
                          isDisabled = false;
                        }

                        return (
                          <button
                            key={ct.name}
                            disabled={isDisabled}
                            onClick={() => {
                              if (editingConfig) {
                                handleConfigUpdate(editingConfig.chartId, { chartType: mapIconNameToStyle(ct.name) });
                              } else if (selectedWidget) {
                                updateWidgetType(selectedWidget.id, ct.name);
                              }
                            }}
                            className={`p-2 rounded-lg border flex flex-col items-center justify-center gap-1 transition-all text-center group cursor-pointer ${
                              isDisabled
                                ? 'opacity-45 cursor-not-allowed border-slate-200 bg-slate-50'
                                : isSelected
                                ? 'border-[#059669] bg-[#ECFDF5] text-[#047857]'
                                : 'border-slate-200 bg-slate-50/50 text-slate-500 hover:text-slate-800 hover:border-slate-400'
                            }`}
                            title={ct.label}
                          >
                            <IconComponent className="h-4 w-4 transition-transform group-hover:scale-105" />
                            <span className="text-[8px] font-bold block truncate max-w-full leading-none">
                              {ct.label.split(' ')[0]}
                            </span>
                          </button>
                        );
                      })}
                    </div>
                  </div>

                  {/* Build Visual Fields form bindings */}
                  <div className="space-y-4 border-t border-slate-200 pt-4">
                    <h3 className="text-xs font-bold text-slate-800 uppercase tracking-wider">
                      Build Visual Fields
                    </h3>
                    {editingConfig ? (
                      <div className="space-y-3.5 text-[10px]">
                        <div className="flex flex-col space-y-1">
                          <span className="text-slate-400 font-semibold">Visual Frame Title:</span>
                          <input
                            type="text"
                            value={editingConfig.title || ''}
                            onChange={(e) => handleConfigUpdate(editingConfig.chartId, { title: e.target.value })}
                            className="bg-white border border-slate-300 text-slate-700 rounded-lg p-2 focus:outline-none focus:border-brand-teal shadow-sm text-xs"
                            placeholder="Enter chart title..."
                          />
                        </div>

                        <div className="flex flex-col space-y-1">
                          <span className="text-slate-400 font-semibold">X-Axis / Legend Values:</span>
                          <select
                            value={editingConfig.xAxisColumn}
                            onChange={(e) => handleConfigUpdate(editingConfig.chartId, { xAxisColumn: e.target.value })}
                            className="bg-white border border-slate-300 text-slate-700 rounded-lg p-2 focus:outline-none focus:border-brand-teal shadow-sm cursor-pointer"
                          >
                            {(records.length > 0 ? Object.keys(records[0]) : allColumns).map((col) => (
                              <option key={col} value={col}>{col}</option>
                            ))}
                          </select>
                        </div>

                        <div className="flex flex-col space-y-1">
                          <span className="text-slate-400 font-semibold">Y-Axis / Column Values:</span>
                          <select
                            value={editingConfig.yAxisColumn}
                            onChange={(e) => handleConfigUpdate(editingConfig.chartId, { yAxisColumn: e.target.value })}
                            className="bg-white border border-slate-300 text-slate-700 rounded-lg p-2 focus:outline-none focus:border-brand-teal shadow-sm cursor-pointer"
                          >
                            {(records.length > 0 ? Object.keys(records[0]) : allColumns).map((col) => (
                              <option key={col} value={col}>{col}</option>
                            ))}
                          </select>
                        </div>
                      </div>
                    ) : selectedWidget ? (
                      <div className="space-y-3.5 text-[10px]">
                        <div className="flex flex-col space-y-1">
                          <span className="text-slate-400 font-semibold">Visual Frame Title:</span>
                          <input
                            type="text"
                            value={selectedWidget.title}
                            onChange={(e) => updateWidgetTitle(selectedWidget.id, e.target.value)}
                            className="bg-white border border-slate-300 text-slate-700 rounded-lg p-2 focus:outline-none focus:border-brand-teal shadow-sm text-xs"
                            placeholder="Enter chart title..."
                          />
                        </div>

                        <div className="flex flex-col space-y-1">
                          <span className="text-slate-400 font-semibold">X-Axis / Legend Values:</span>
                          <select
                            value={selectedWidget.xAxisColumn}
                            onChange={(e) => updateWidgetColumns(selectedWidget.id, e.target.value, selectedWidget.yAxisColumn)}
                            className="bg-white border border-slate-300 text-slate-700 rounded-lg p-2 focus:outline-none focus:border-brand-teal shadow-sm"
                          >
                            {datasetColumns.map((col) => (
                              <option key={col} value={col}>{col}</option>
                            ))}
                          </select>
                        </div>

                        <div className="flex flex-col space-y-1">
                          <span className="text-slate-400 font-semibold">Y-Axis / Column Values:</span>
                          <select
                            value={selectedWidget.yAxisColumn}
                            onChange={(e) => updateWidgetColumns(selectedWidget.id, selectedWidget.xAxisColumn, e.target.value)}
                            className="bg-white border border-slate-300 text-slate-700 rounded-lg p-2 focus:outline-none focus:border-brand-teal shadow-sm"
                          >
                            {datasetColumns.map((col) => (
                              <option key={col} value={col}>{col}</option>
                            ))}
                          </select>
                        </div>

                        <div className="flex flex-col space-y-1">
                          <span className="text-slate-400 font-semibold">Aggregation:</span>
                          <select
                            value={selectedWidget.aggregation || parseWidgetAggregation(selectedWidget.filters_json)}
                            onChange={(e) => updateWidgetAggregation(selectedWidget.id, e.target.value as 'sum' | 'mean' | 'count')}
                            className="bg-white border border-slate-300 text-slate-700 rounded-lg p-2 focus:outline-none focus:border-brand-teal shadow-sm"
                          >
                            <option value="sum">Sum (Total)</option>
                            <option value="mean">Average (Mean)</option>
                            <option value="count">Count (Rows)</option>
                          </select>
                        </div>

                        <div className="flex flex-col space-y-1">
                          <span className="text-slate-400 font-semibold">Color Palette:</span>
                          <select
                            value={selectedWidget.colorPalette}
                            onChange={(e) => updateWidgetPalette(selectedWidget.id, e.target.value)}
                            className="bg-white border border-slate-300 text-slate-700 rounded-lg p-2 focus:outline-none focus:border-brand-teal shadow-sm"
                          >
                            <option value="emerald">Forest Emerald</option>
                            <option value="blue">Teal / Emerald</option>
                            <option value="amber">Warm Amber</option>
                            <option value="rose">Sunset Rose</option>
                            <option value="violet">Deep Teal</option>
                            <option value="cyan">Deep Cyan</option>
                          </select>
                        </div>

                        {/* Presentation Toggles */}
                        <div className="space-y-2 pt-2 border-t border-slate-200">
                          <label className="flex items-center space-x-2 text-slate-600 cursor-pointer">
                            <input
                              type="checkbox"
                              checked={selectedWidget.showGrid}
                              onChange={(e) => updateWidgetPresentation(selectedWidget.id, 'showGrid', e.target.checked)}
                              className="rounded bg-white border-slate-300 text-brand-teal focus:ring-0"
                            />
                            <span>Show Gridlines</span>
                          </label>
                          <label className="flex items-center space-x-2 text-slate-600 cursor-pointer">
                            <input
                              type="checkbox"
                              checked={selectedWidget.showLabels}
                              onChange={(e) => updateWidgetPresentation(selectedWidget.id, 'showLabels', e.target.checked)}
                              className="rounded bg-white border-slate-300 text-brand-teal focus:ring-0"
                            />
                            <span>Show Value Labels</span>
                          </label>
                          {isSplineApplicable(selectedWidget.type) && (
                            <label className="flex items-center space-x-2 text-slate-600 cursor-pointer">
                              <input
                                type="checkbox"
                                checked={selectedWidget.smooth}
                                onChange={(e) => updateWidgetPresentation(selectedWidget.id, 'smooth', e.target.checked)}
                                className="rounded bg-white border-slate-300 text-brand-teal focus:ring-0"
                              />
                              <span>Enable Smooth (Spline)</span>
                            </label>
                          )}
                        </div>
                      </div>
                    ) : (
                      <p className="text-[10px] text-slate-400 italic">
                        Select a visual frame on the canvas to configure its fields.
                      </p>
                    )}
                  </div>
                </div>
              </div>

            </div>
          )}

          {/* Expand sidebar trigger tab floating on the right side if closed */}
          {!isSidebarOpen && (
            <button
              onClick={() => setIsSidebarOpen(true)}
              className="fixed right-6 top-1/2 -translate-y-1/2 bg-white border border-slate-200 rounded-full p-3 shadow-md z-30 hover:bg-slate-50 text-slate-600 hover:text-slate-800 transition-all transform hover:scale-105 active:scale-95 cursor-pointer border-brand-teal/20"
              title="Expand Visualizations Panel"
            >
              <Sliders className="h-5 w-5 text-brand-teal" />
            </button>
          )}
        </div>
      )}


      {/* Portable Interactive HTML Dashboard Export Warning Modal */}
      {showInteractiveExportModal && activeDataset && (
        <div className="fixed inset-0 bg-slate-900/40 backdrop-blur-sm z-50 flex items-center justify-center p-4 no-export">
          <div className="bg-white border border-slate-200 rounded-2xl p-6 max-w-md w-full shadow-xl space-y-4 relative">
            <button
              type="button"
              onClick={() => !interactiveExporting && setShowInteractiveExportModal(false)}
              className="absolute right-4 top-4 text-slate-400 hover:text-slate-700 font-bold cursor-pointer"
              aria-label="Close modal"
            >
              ✕
            </button>
            <div className="flex items-center space-x-2.5 border-b border-slate-100 pb-3">
              <Download className="h-5 w-5 text-[#059669]" />
              <h4 className="text-sm font-bold text-slate-900">Export Interactive Dashboard (.HTML)</h4>
            </div>
            <div className="space-y-3 text-xs text-slate-600 leading-relaxed">
              <p>
                Exports <strong>{activeDataset.filename}</strong> ({(activeDataset.row_count ?? recordsMeta.totalRows ?? 0).toLocaleString()} rows)
                as a single self-contained, offline Power BI-style interactive HTML dashboard with cross-filtering,
                slicers, saved widgets, live correlations, and a searchable/sortable table.
              </p>
              <div className="bg-amber-50 border border-amber-200 text-amber-900 rounded-lg p-3">
                <strong>Privacy &amp; Security Notice:</strong> The exported HTML file embeds the complete dataset
                snapshot and can be opened offline by anyone who receives the file. No API keys, JWTs, credentials,
                or unrelated workspace data are included.
              </div>
              {interactiveExportStatus?.tone === 'error' && (
                <div className="bg-rose-50 border border-rose-200 text-rose-800 rounded-lg p-2.5">
                  {interactiveExportStatus.message}
                </div>
              )}
            </div>
            <div className="flex justify-end gap-2 pt-2 border-t border-slate-100">
              <button
                type="button"
                onClick={() => setShowInteractiveExportModal(false)}
                disabled={interactiveExporting}
                className="px-4 py-2 rounded-lg border border-slate-200 text-xs font-semibold text-slate-700 hover:bg-slate-50 cursor-pointer disabled:opacity-50"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={handleConfirmInteractiveExport}
                disabled={interactiveExporting}
                className="inline-flex items-center space-x-1.5 px-4 py-2 rounded-lg bg-[#059669] hover:bg-[#047857] text-white text-xs font-bold cursor-pointer disabled:opacity-60"
              >
                {interactiveExporting ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Download className="h-3.5 w-3.5" />}
                <span>{interactiveExporting ? 'Generating...' : 'Download .HTML'}</span>
              </button>
            </div>
          </div>
        </div>
      )}

      {/* PowerPoint slide builder modal */}
      {showPptxModal && (
        <div className="fixed inset-0 bg-slate-900/40 backdrop-blur-sm z-50 flex items-center justify-center p-4 animate-fadeIn no-export">
          <div className="bg-white border border-slate-200 rounded-2xl p-6 max-w-md w-full shadow-xl space-y-4 relative">
            <button
              onClick={() => setShowPptxModal(false)}
              className="absolute right-4 top-4 text-slate-400 hover:text-slate-650 font-bold"
            >
              ✕
            </button>
            <div className="flex items-center space-x-2.5 text-amber-500 border-b border-slate-100 pb-3">
              <Tv className="h-5 w-5" />
              <h4 className="text-xs font-bold uppercase tracking-wider text-slate-800">
                Executive slide builder
              </h4>
            </div>
            
            <div className="space-y-4 text-xs text-slate-600 leading-relaxed font-sans">
              <p>Select the slide sections to compile into your executive PowerPoint (.pptx) deck:</p>
              
              <div className="space-y-3 bg-slate-50 p-4 rounded-xl border border-slate-150">
                <label className="flex items-center space-x-2.5 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={pptxSections.health}
                    onChange={(e) => setPptxSections({ ...pptxSections, health: e.target.checked })}
                    className="h-4 w-4 text-brand-teal focus:ring-brand-teal border-slate-300 rounded cursor-pointer"
                  />
                  <span className="font-semibold text-slate-700">Data Health Scorecard</span>
                </label>
                
                <label className="flex items-center space-x-2.5 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={pptxSections.simulation}
                    onChange={(e) => setPptxSections({ ...pptxSections, simulation: e.target.checked })}
                    className="h-4 w-4 text-brand-teal focus:ring-brand-teal border-slate-300 rounded cursor-pointer"
                  />
                  <span className="font-semibold text-slate-700">What-If Simulation Projections</span>
                </label>
                
                <label className="flex items-center space-x-2.5 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={pptxSections.segmentation}
                    onChange={(e) => setPptxSections({ ...pptxSections, segmentation: e.target.checked })}
                    className="h-4 w-4 text-brand-teal focus:ring-brand-teal border-slate-300 rounded cursor-pointer"
                  />
                  <span className="font-semibold text-slate-700">Customer Segmentation Badges</span>
                </label>
              </div>

              {pptxGenerating ? (
                <div className="space-y-2 pt-2">
                  <div className="flex justify-between items-center text-[10px] font-bold text-slate-400 uppercase tracking-wider">
                    <span>Generating Slide Deck...</span>
                    <span className="animate-pulse">Loading AI Narrative...</span>
                  </div>
                  <div className="w-full bg-slate-100 rounded-full h-2.5 overflow-hidden">
                    <div className="bg-gradient-to-r from-amber-500 to-orange-600 h-2.5 rounded-full w-2/3 animate-pulse"></div>
                  </div>
                </div>
              ) : (
                <button
                  onClick={handleGeneratePptx}
                  className="w-full flex items-center justify-center space-x-1.5 px-4 py-2.5 bg-gradient-to-r from-amber-500 to-orange-600 hover:from-amber-600 hover:to-orange-700 text-white font-bold text-xs rounded-lg transition-all shadow-sm cursor-pointer"
                >
                  <Download className="h-4 w-4" />
                  <span>Build Executive PowerPoint Deck</span>
                </button>
              )}
            </div>
          </div>
        </div>
      )}
      {isFlyoutOpen && editingConfig && (
        <div className="fixed inset-0 z-50 overflow-hidden font-sans no-export">
          <div className="absolute inset-0 bg-slate-900/50 backdrop-blur-sm transition-opacity" onClick={() => setIsFlyoutOpen(false)} />
          <div className="fixed inset-y-0 right-0 max-w-sm w-full bg-white shadow-2xl flex flex-col justify-between border-l border-slate-200 z-50 animate-slideOver">
            <div className="p-6 space-y-6 overflow-y-auto max-h-[calc(100vh-100px)]">
              <div className="flex items-center justify-between border-b border-slate-100 pb-4">
                <h3 className="text-sm font-black text-slate-800 uppercase tracking-wider">
                  Visualization Layout Editor
                </h3>
                <button 
                  onClick={() => setIsFlyoutOpen(false)}
                  className="text-slate-400 hover:text-slate-650 cursor-pointer"
                >
                  <svg xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24" strokeWidth={2} stroke="currentColor" className="w-5 h-5">
                    <path strokeLinecap="round" strokeLinejoin="round" d="M6 18 18 6M6 6l12 12" />
                  </svg>
                </button>
              </div>

              <div className="space-y-4">
                {/* Chart Title Customization */}
                <div>
                  <label className="block text-[10px] font-extrabold text-slate-400 uppercase tracking-wider mb-1">Chart Display Title</label>
                  <input 
                    type="text" 
                    value={editingConfig.title || ''} 
                    onChange={(e) => handleConfigUpdate(editingConfig.chartId, { title: e.target.value })}
                    className="w-full bg-white border border-slate-300 text-xs px-3 py-2.5 rounded-lg focus:outline-none focus:border-brand-teal text-slate-700 font-bold"
                  />
                </div>

                {/* 1. X-Axis Property */}
                <div>
                  <label className="block text-[10px] font-extrabold text-slate-400 uppercase tracking-wider mb-1">X-Axis Property</label>
                  <select 
                    value={editingConfig.xAxisColumn} 
                    onChange={(e) => handleConfigUpdate(editingConfig.chartId, { xAxisColumn: e.target.value })}
                    className="w-full bg-white border border-slate-300 text-xs px-3 py-2.5 rounded-lg focus:outline-none focus:border-brand-teal text-slate-700 font-bold cursor-pointer"
                  >
                    {(records.length > 0 ? Object.keys(records[0]) : allColumns).map(col => (
                      <option key={col} value={col}>{col}</option>
                    ))}
                  </select>
                </div>

                {/* 2. Y-Axis Property */}
                <div>
                  <label className="block text-[10px] font-extrabold text-slate-400 uppercase tracking-wider mb-1">Y-Axis Property</label>
                  <select 
                    value={editingConfig.yAxisColumn} 
                    onChange={(e) => handleConfigUpdate(editingConfig.chartId, { yAxisColumn: e.target.value })}
                    className="w-full bg-white border border-slate-300 text-xs px-3 py-2.5 rounded-lg focus:outline-none focus:border-brand-teal text-slate-700 font-bold cursor-pointer"
                  >
                    {(records.length > 0 ? Object.keys(records[0]) : allColumns).map(col => (
                      <option key={col} value={col}>{col}</option>
                    ))}
                  </select>
                </div>

                {/* 3. Visualization Style Override */}
                <div>
                  <label className="block text-[10px] font-extrabold text-slate-400 uppercase tracking-wider mb-1">Visualization Style Override</label>
                  <select 
                    value={editingConfig.chartType} 
                    onChange={(e) => handleConfigUpdate(editingConfig.chartId, { chartType: e.target.value })}
                    className="w-full bg-white border border-slate-300 text-xs px-3 py-2.5 rounded-lg focus:outline-none focus:border-brand-teal text-slate-700 font-bold cursor-pointer"
                  >
                    {['Bar', 'Line', 'Smooth Area', 'Radial Speedometer Gauge', 'Donut Ring Chart', 'Scatter-Heatmap Grid', 'Radar Cluster Web', 'Interactive Tabular Grid Matrix'].map(style => (
                      <option key={style} value={style}>{style}</option>
                    ))}
                  </select>
                </div>
              </div>
            </div>

            <div className="p-6 bg-slate-50 border-t border-slate-100 flex gap-3 z-20">
              <button 
                type="button"
                onClick={() => setIsFlyoutOpen(false)}
                className="w-full px-4 py-2 bg-brand-teal hover:bg-brand-teal/90 text-white font-bold text-xs rounded-lg shadow transition-colors cursor-pointer text-center"
              >
                Close Editor
              </button>
            </div>
          </div>
        </div>
      )}
      {activeWorkspaceId && userEmail && (
        <MultiplayerCanvas
          workspaceId={activeWorkspaceId}
          userEmail={userEmail}
          canEdit={canEditData}
          onSliderTick={handleSliderTick}
          growthRate={growthRate}
          attritionRate={attritionRate}
        />
      )}
    </div>
  );
};
