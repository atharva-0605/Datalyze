import { useState, useCallback } from 'react';
import axios, { AxiosProgressEvent } from 'axios';
import { useWorkspace } from '../context/WorkspaceContext';

export interface Dataset {
  id: number;
  uuid: string;
  filename: string;
  storage_path: string;
  file_size: number;
  content_type: string;
  row_count: number | null;
  column_count: number | null;
  health_score: number | null;
  health_report: {
    health_score: number;
    score_breakdown?: {
      completeness_score: number;
      completeness_weight: number;
      uniqueness_score: number;
      uniqueness_weight: number;
      consistency_score: number;
      consistency_weight: number;
    };
    summary: {
      total_rows: number;
      total_columns: number;
      total_cells: number;
      missing_cells: number;
      missing_percentage: number;
      duplicate_rows: number;
      duplicate_percentage: number;
      mismatch_cells?: number;
    };
    columns: Record<string, {
      type: string;
      inferred_type: string;
      missing_count: number;
      missing_percentage: number;
      mismatch_count: number;
      unique_count?: number;
      is_constant?: boolean;
      negative_count?: number;
      outliers?: { count: number; percentage: number; lower_bound: number; upper_bound: number };
    }>;
    anomalies?: Array<{
      id: string;
      column: string;
      kind: string;
      count: number;
      percentage: number;
      severity: string;
      message: string;
    }>;
    ingestion_meta?: {
      format?: string;
      encoding?: string | null;
      delimiter?: string | null;
      available_sheets?: string[];
      selected_sheet?: string | null;
      warnings?: string[];
    };
    original_dataset_uuid?: string;
    suggested_actions: string[];
  } | null;
  workspace_id: number;
  uploaded_by_id: number | null;
  created_at: string;
  template_id?: number | null;
  template_key?: string | null;
}

export interface HealOptions {
  drop_duplicates?: boolean;
  fill_missing?: boolean;
  trim_whitespace?: boolean;
  coerce_types?: boolean;
  numeric_strategy?: 'median' | 'mean';
  categorical_strategy?: 'mode' | 'placeholder';
}

export interface HealResponse {
  dataset_uuid: string;
  original_health_score: number;
  new_health_score: number;
  changes_made: {
    rows_before?: number;
    rows_after?: number;
    missing_before?: number;
    missing_after?: number;
    duplicates_removed: number;
    whitespace_trimmed_cells?: number;
    columns_imputed: Record<string, {
      count: number;
      strategy: string;
      value: any;
    }>;
    types_coerced: string[];
    unresolved_issues?: string[];
  };
  healed_filename: string;
  healed_profile?: Dataset['health_report'];
}

export interface DatasetRecordsResult {
  records: Record<string, any>[];
  totalRows: number;
  returnedRows: number;
  isTruncated: boolean;
}

export const useDatasets = () => {
  const { activeWorkspaceId } = useWorkspace();
  const [datasets, setDatasets] = useState<Dataset[]>([]);
  const [loading, setLoading] = useState<boolean>(false);
  const [uploadProgress, setUploadProgress] = useState<number>(0);
  const [error, setError] = useState<string | null>(null);

  const getHeaders = useCallback(() => {
    const token = localStorage.getItem('token');
    return {
      'Authorization': `Bearer ${token}`,
      'X-Workspace-ID': activeWorkspaceId
    };
  }, [activeWorkspaceId]);

  const fetchDatasets = useCallback(async () => {
    if (!activeWorkspaceId) throw new Error("No active workspace selected");
    setLoading(true);
    setError(null);
    try {
      const response = await axios.get<Dataset[]>('/api/v1/datasets/', {
        headers: getHeaders()
      });
      setDatasets(response.data);
      return response.data;
    } catch (err: any) {
      setError(err.response?.data?.detail || 'Failed to fetch datasets');
      throw err;
    } finally {
      setLoading(false);
    }
  }, [activeWorkspaceId, getHeaders]);

  const getDataset = useCallback(async (uuid: string) => {
    if (!activeWorkspaceId) throw new Error("No active workspace selected");
    setLoading(true);
    setError(null);
    try {
      const response = await axios.get<Dataset>(`/api/v1/datasets/${uuid}`, {
        headers: getHeaders()
      });
      return response.data;
    } catch (err: any) {
      setError(err.response?.data?.detail || 'Failed to load dataset details');
      throw err;
    } finally {
      setLoading(false);
    }
  }, [activeWorkspaceId, getHeaders]);

  const uploadDataset = useCallback(async (
    file: File,
    dropDuplicates: boolean = false,
    fillMissing: boolean = false,
    mappings?: string,
    templateId?: number,
    templateKey?: string,
    trimWhitespace: boolean = false,
    sheetName?: string,
  ) => {
    if (!activeWorkspaceId) throw new Error("No active workspace selected");
    setLoading(true);
    setError(null);
    setUploadProgress(0);

    const formData = new FormData();
    formData.append('file', file);
    if (mappings) {
      formData.append('mappings', mappings);
    }
    if (templateId) {
      formData.append('template_id', String(templateId));
    }
    if (templateKey) {
      formData.append('template_key', templateKey);
    }
    if (sheetName) {
      formData.append('sheet_name', sheetName);
    }

    try {
      const response = await axios.post<Dataset>(
        `/api/v1/datasets/upload?drop_duplicates=${dropDuplicates}&fill_missing=${fillMissing}&trim_whitespace=${trimWhitespace}`, 
        formData, 
        {
          headers: {
            ...getHeaders(),
            'Content-Type': 'multipart/form-data',
          },
          onUploadProgress: (progressEvent: AxiosProgressEvent) => {
            const percentCompleted = progressEvent.total
              ? Math.round((progressEvent.loaded * 100) / progressEvent.total)
              : 0;
            setUploadProgress(percentCompleted);
          },
        }
      );

      await fetchDatasets();
      return response.data;
    } catch (err: any) {
      setError(err.response?.data?.detail || 'File upload failed');
      throw err;
    } finally {
      setLoading(false);
      setUploadProgress(0);
    }
  }, [activeWorkspaceId, fetchDatasets, getHeaders]);

  const healDataset = useCallback(async (uuid: string, options?: HealOptions) => {
    if (!activeWorkspaceId) throw new Error("No active workspace selected");
    setLoading(true);
    setError(null);
    try {
      const response = await axios.post<HealResponse>(
        `/api/v1/datasets/${uuid}/heal`,
        options || {},
        {
          headers: getHeaders()
        }
      );
      await fetchDatasets();
      return response.data;
    } catch (err: any) {
      setError(err.response?.data?.detail || 'Failed to auto-heal dataset');
      throw err;
    } finally {
      setLoading(false);
    }
  }, [activeWorkspaceId, fetchDatasets, getHeaders]);

  const generateReport = useCallback(async (uuid: string, title?: string, notes?: string) => {
    if (!activeWorkspaceId) throw new Error("No active workspace selected");
    setLoading(true);
    setError(null);
    try {
      const response = await axios.post(
        '/api/v1/reports/generate',
        {
          dataset_uuid: uuid,
          title: title || 'Datalyze AI - Data Audit & Profiling Report',
          custom_notes: notes || null,
        },
        {
          responseType: 'blob', // Expect binary file back
          headers: getHeaders()
        }
      );
      
      const contentType = (response.headers['content-type'] as string) || 'application/pdf';
      const fileExtension = contentType.includes('text/html') ? 'html' : 'pdf';
      const blob = new Blob([response.data], { type: contentType });
      
      const downloadUrl = window.URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = downloadUrl;
      link.setAttribute('download', `datalyze_report_${uuid}.${fileExtension}`);
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.URL.revokeObjectURL(downloadUrl);
    } catch (err: any) {
      setError('Failed to generate dataset quality report');
      throw err;
    } finally {
      setLoading(false);
    }
  }, [activeWorkspaceId, getHeaders]);

  const getAiSummary = useCallback(async (uuid: string): Promise<string> => {
    if (!activeWorkspaceId) throw new Error("No active workspace selected");
    setLoading(true);
    setError(null);
    try {
      const response = await axios.get<{ summary: string }>(`/api/v1/datasets/${uuid}/ai-summary`, {
        headers: getHeaders()
      });
      return response.data.summary;
    } catch (err: any) {
      setError(err.response?.data?.detail || 'Failed to load AI health summary');
      throw err;
    } finally {
      setLoading(false);
    }
  }, [activeWorkspaceId, getHeaders]);

  const submitNlpQuery = useCallback(async (uuid: string, question: string): Promise<NLPQueryResponse> => {
    if (!activeWorkspaceId) throw new Error("No active workspace selected");
    setLoading(true);
    setError(null);
    try {
      const response = await axios.post<NLPQueryResponse>(
        `/api/v1/datasets/${uuid}/nlp-query`, 
        { question },
        { headers: getHeaders() }
      );
      return response.data;
    } catch (err: any) {
      setError(err.response?.data?.detail || 'Failed to process natural language query');
      throw err;
    } finally {
      setLoading(false);
    }
  }, [activeWorkspaceId, getHeaders]);

  const getDatasetRecords = useCallback(async (uuid: string, limit?: number): Promise<Record<string, any>[]> => {
    const result = await getDatasetRecordsWithMeta(uuid, limit);
    return result.records;
  }, [activeWorkspaceId, getHeaders]);

  const getDatasetRecordsWithMeta = useCallback(async (uuid: string, limit?: number): Promise<DatasetRecordsResult> => {
    if (!activeWorkspaceId) throw new Error("No active workspace selected");
    setLoading(true);
    setError(null);
    try {
      const response = await axios.get<Record<string, any>[]>(`/api/v1/datasets/${uuid}/records`, {
        params: limit ? { limit } : undefined,
        headers: getHeaders()
      });
      const records = response.data;
      const totalHeader = parseInt(String(response.headers['x-total-rows'] ?? records.length), 10);
      const returnedHeader = parseInt(String(response.headers['x-returned-rows'] ?? records.length), 10);
      const isTruncated = String(response.headers['x-is-truncated'] ?? 'false').toLowerCase() === 'true';
      return {
        records,
        totalRows: Number.isNaN(totalHeader) ? records.length : totalHeader,
        returnedRows: Number.isNaN(returnedHeader) ? records.length : returnedHeader,
        isTruncated,
      };
    } catch (err: any) {
      setError(err.response?.data?.detail || 'Failed to load dataset records');
      throw err;
    } finally {
      setLoading(false);
    }
  }, [activeWorkspaceId, getHeaders]);

  const downloadHealedDataset = useCallback(async (datasetId: string, filename: string): Promise<void> => {
    if (!activeWorkspaceId) throw new Error("No active workspace selected");
    setLoading(true);
    setError(null);
    try {
      const response = await axios.get(`/api/v1/datasets/${datasetId}/download-healed`, {
        responseType: 'blob',
        headers: getHeaders()
      });
      const contentType = String(response.headers['content-type'] || 'application/octet-stream');
      const blob = new Blob([response.data], { type: contentType });
      const downloadUrl = window.URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = downloadUrl;
      link.setAttribute('download', filename.startsWith('healed_') ? filename : `healed_${filename}`);
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.URL.revokeObjectURL(downloadUrl);
    } catch (err: any) {
      setError('Failed to download healed dataset spreadsheet');
      throw err;
    } finally {
      setLoading(false);
    }
  }, [activeWorkspaceId, getHeaders]);

  const downloadDatasetFile = useCallback(async (datasetId: string, filename: string): Promise<void> => {
    if (!activeWorkspaceId) throw new Error("No active workspace selected");
    setLoading(true);
    setError(null);
    try {
      const response = await axios.get(`/api/v1/datasets/${datasetId}/download`, {
        responseType: 'blob',
        headers: getHeaders()
      });
      const contentType = String(response.headers['content-type'] || 'application/octet-stream');
      const blob = new Blob([response.data], { type: contentType });
      const downloadUrl = window.URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = downloadUrl;
      link.setAttribute('download', filename);
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.URL.revokeObjectURL(downloadUrl);
    } catch (err: any) {
      setError('Failed to download dataset file');
      throw err;
    } finally {
      setLoading(false);
    }
  }, [activeWorkspaceId, getHeaders]);

  return {
    datasets,
    loading,
    uploadProgress,
    error,
    fetchDatasets,
    getDataset,
    uploadDataset,
    healDataset,
    generateReport,
    getAiSummary,
    submitNlpQuery,
    getDatasetRecords,
    getDatasetRecordsWithMeta,
    downloadHealedDataset,
    downloadDatasetFile,
  };
};

export interface NLPFilter {
  column: string;
  operator: string;
  value: any;
}

export interface NLPQueryResponse {
  target_column: string | null;
  aggregation: string;
  filters: NLPFilter[];
  status?: string | null;
  calculated_value?: any;
  matched_rows_count?: number | null;
  error_message?: string | null;
}
