export type ProfileSlug =
  | "workplace_safety"
  | "visual_assistance"
  | "classroom_intelligence"
  | "human_activity"
  | "multipurpose_cv";

export interface HealthStatus {
  status: string;
  app_name: string;
  version: string;
  environment: string;
  database_connected: boolean;
  active_profile_slug: ProfileSlug | null;
  timestamp: string;
}

export interface IntelligenceProfile {
  id: number;
  slug: ProfileSlug;
  name: string;
  tagline: string;
  description: string;
  is_active: boolean;
  config_json: Record<string, unknown>;
  updated_at: string;
}

export interface SystemCapabilities {
  app_name: string;
  version: string;
  local_processing_only: boolean;
  continuous_recording_enabled: boolean;
  external_upload_allowed: boolean;
  facial_recognition_enabled: boolean;
  biometric_identification_enabled: boolean;
  ephemeral_filesystem?: boolean;
  evidence_snapshot_storage?: string;
  installed_packages: Record<string, boolean>;
  limitations: string[];
  available_profiles: IntelligenceProfile[];
}

export interface CameraDevice {
  index: number;
  name: string;
  available: boolean;
  source_type: "opencv_webcam" | "browser_webcam" | "synthetic_test";
}

export interface CameraStatus {
  running: boolean;
  source: "opencv_webcam" | "browser_webcam" | "synthetic_test" | "idle";
  device_index: number;
  device_label: string;
  session_id: number | null;
  frames_processed: number;
  fps: number;
  is_test_mode: boolean;
  last_error: string | null;
  active_profile_slug: ProfileSlug;
}

export interface DetectionObject {
  label: string;
  confidence: number;
  bbox: [number, number, number, number];
  track_id?: number | null;
  category?: string;
  activity?: string;
  activity_confidence?: number;
  landmarks_count?: number;
}

export interface PoseLandmarkPoint {
  index: number;
  x: number;
  y: number;
  z: number;
  visibility: number;
  presence: number;
}

export type RiskLevel = "LOW" | "MEDIUM" | "HIGH";

export interface TrackSummary {
  track_id: number;
  bbox: [number, number, number, number];
  confidence: number;
  velocity: [number, number];
  speed: number;
  dwell_seconds: number;
  activity: string;
  activity_confidence: number;
  is_fall_candidate?: boolean;
  requires_verification?: boolean;
  is_anomalous?: boolean;
  is_loitering?: boolean;
  risk_level?: RiskLevel;
  hand_raised?: boolean;
  posture_metrics?: Record<string, unknown>;
  landmarks?: PoseLandmarkPoint[];
  activity_reasons?: string[];
  model_source?: string;
  ppe_status?: {
    helmet: string;
    safety_vest: string;
    method: string;
  };
  in_restricted_zone?: boolean;
}

export interface BehaviourConfig {
  fall_detection_enabled: boolean;
  loitering_detection_enabled: boolean;
  restricted_zone_enabled: boolean;
  unusual_movement_enabled: boolean;
  restricted_zone_polygon: number[][];
  loitering_duration_seconds: number;
  min_consecutive_frames: number;
  event_confidence_threshold: number;
  fall_confidence_threshold: number;
  cooldown_seconds: number;
  unusual_speed_threshold: number;
}

export interface BehaviourEventNotification {
  event_type: string;
  risk_level: RiskLevel;
  confidence: number;
  timestamp: string;
  camera_id: string;
  track_id: number;
  summary: string;
  is_candidate: boolean;
  requires_verification: boolean;
  consecutive_frames: number;
  incident_id?: number | null;
}

export interface BehaviourIncident {
  id: number;
  session_id: number | null;
  event_id: number | null;
  profile_slug: string;
  incident_type: string;
  risk_level: RiskLevel | string;
  status: "open" | "acknowledged" | "resolved";
  summary: string;
  requires_verification: boolean;
  is_candidate: boolean;
  confidence: number;
  camera_id: string;
  track_id: number | null;
  consecutive_frames: number;
  acknowledged_by: string | null;
  resolved_at: string | null;
  created_at: string;
}

export interface VisionStatus {
  backend: string;
  model_loaded: boolean;
  status: string;
  model_path: string;
  confidence_threshold: number;
  presence_threshold: number;
  tracking_threshold: number;
  num_poses: number;
  inference_ms: number;
  avg_inference_ms: number;
  inference_fps: number;
  frames_analyzed: number;
  activity_model_source: string;
  last_error: string | null;
}

export interface OCRItem {
  text: string;
  confidence: number;
  bbox: number[][];
}

export interface LiveFrameTelemetry {
  type: "frame" | "status" | "error";
  timestamp: string;
  session_id: number | null;
  profile_slug: ProfileSlug;
  is_test_mode: boolean;
  camera_source: string;
  fps: number;
  frames_processed: number;
  frame_width?: number;
  frame_height?: number;
  person_count: number;
  detections: DetectionObject[];
  tracks: TrackSummary[];
  ocr_items: OCRItem[];
  ocr_text: string;
  activities: Record<string, number>;
  profile_insights: Record<string, unknown>;
  frame_jpeg?: string;
  model_info?: Partial<VisionStatus> & Record<string, unknown>;
  detail?: string;
}

export interface DetectionEventRecord {
  id: number;
  session_id: number | null;
  profile_slug: string;
  event_type: string;
  category: string;
  severity: "info" | "warning" | "critical";
  title: string;
  description: string;
  person_count: number;
  objects_json: Array<{ label: string; confidence: number }>;
  ocr_text: string | null;
  confidence: number;
  metadata_json: Record<string, unknown>;
  created_at: string;
}

export interface SafetyIncidentRecord {
  id: number;
  session_id: number | null;
  event_id: number | null;
  profile_slug: string;
  incident_type: string;
  severity: string;
  status: "open" | "acknowledged" | "resolved";
  summary: string;
  requires_verification: boolean;
  acknowledged_by: string | null;
  resolved_at: string | null;
  created_at: string;
}

export interface ConsentRecordItem {
  id: number;
  purpose: string;
  granted: boolean;
  scope_description: string;
  granted_at: string | null;
  revoked_at: string | null;
  updated_at: string;
}

export interface ChatMessageItem {
  id: number;
  conversation_id: string;
  role: "user" | "assistant" | "system";
  content: string;
  profile_slug: string | null;
  grounding_summary_json: Record<string, unknown>;
  provider_used: string;
  created_at: string;
}

export interface NotificationSetting {
  enabled: boolean;
  browser_notifications_enabled: boolean;
  sound_enabled: boolean;
  min_severity: RiskLevel | string;
  cooldown_seconds: number;
  muted_cameras_json: string[];
  camera_routes_json: Record<string, { min_severity?: string; channels?: string[] }>;
  updated_at: string;
}

export interface AlertNotificationItem {
  id: number;
  incident_id: number | null;
  session_id: number | null;
  camera_id: string;
  event_type: string;
  severity: RiskLevel | string;
  title: string;
  message: string;
  confidence: number;
  channels_json: string[];
  status: "unread" | "read" | "acknowledged" | "resolved";
  acknowledged_by: string | null;
  acknowledged_at: string | null;
  resolved_at: string | null;
  created_at: string;
}

export interface IncidentTimelineEntry {
  id: number;
  incident_id: number;
  action: string;
  actor: string;
  note: string;
  created_at: string;
}

export interface IncidentEvidenceItem {
  id: number;
  incident_id: number;
  mime_type: string;
  file_size_bytes: number;
  sha256_hash: string;
  purpose: string;
  created_at: string;
}

export interface IncidentDetail extends BehaviourIncident {
  resolution_notes: string | null;
  timeline: IncidentTimelineEntry[];
  evidence_items: IncidentEvidenceItem[];
}

export interface EvidencePolicy {
  snapshot_capture_enabled: boolean;
  retention_days: number;
  auto_purge_enabled: boolean;
  updated_at: string;
}

export interface RegisteredCamera {
  id: number;
  camera_id: string;
  name: string;
  location: string;
  source_type: "browser_webcam" | "opencv_webcam" | "synthetic_test";
  device_index: number;
  browser_device_id: string | null;
  enabled: boolean;
  status: string;
  running: boolean;
  session_id: number | null;
  frames_processed: number;
  fps: number;
  uptime_seconds: number;
  is_test_mode: boolean;
  last_error: string | null;
  open_incidents: number;
  total_incidents: number;
  created_at: string;
  updated_at: string;
}

export interface CameraFleetHealth {
  total_cameras: number;
  active_cameras: number;
  degraded_cameras: number;
  disabled_cameras: number;
  cameras: RegisteredCamera[];
  platform_notes: string[];
}

export interface SafetyProfileConfig {
  id: number;
  slug: string;
  name: string;
  description: string;
  is_active: boolean;
  rules_json: {
    fall_detection_enabled: boolean;
    loitering_detection_enabled: boolean;
    restricted_zone_enabled: boolean;
    unusual_movement_enabled: boolean;
    restricted_zone_polygon: number[][];
    loitering_duration_seconds: number;
    min_consecutive_frames: number;
    event_confidence_threshold: number;
    fall_confidence_threshold: number;
    cooldown_seconds: number;
    unusual_speed_threshold: number;
  };
  alert_rules_json: {
    min_severity: string;
    sound_enabled: boolean;
    cooldown_seconds: number;
  };
  updated_at: string;
}

export interface AnalyticsOverview {
  start_date: string | null;
  end_date: string | null;
  total_incidents: number;
  resolved_incidents: number;
  pending_incidents: number;
  acknowledged_incidents: number;
  risk_distribution: Array<{ risk_level: string; count: number }>;
  trends_by_date: Array<{ date: string; total: number; resolved: number; high_risk: number }>;
  camera_analytics: Array<{
    camera_id: string;
    incidents: number;
    open_incidents: number;
    sessions: number;
    frames: number;
  }>;
  event_type_distribution: Array<{ event_type: string; count: number }>;
  monitoring_uptime_seconds: number;
  total_sessions: number;
  active_sessions: number;
  total_frames_processed: number;
  avg_stream_fps: number;
  performance_metrics: {
    avg_inference_ms: number;
    latest_inference_ms: number;
    inference_fps: number;
    frames_analyzed: number;
    avg_detection_confidence: number;
    model_loaded: boolean;
  };
}

export type UserRole =
  | "administrator"
  | "security_manager"
  | "monitoring_operator"
  | "viewer";

export interface AuthUser {
  id: number;
  username: string;
  display_name: string;
  role: UserRole;
  is_active: boolean;
  created_at: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  expires_at: string;
  user: AuthUser;
}

export interface AuditLogItem {
  id: number;
  category: string;
  action: string;
  actor_user_id: number | null;
  actor_username: string;
  resource_type: string;
  resource_id: string | null;
  details_json: Record<string, unknown>;
  created_at: string;
}

export interface DataRetentionPolicy {
  audit_log_retention_days: number;
  incident_archive_days: number;
  inactive_session_retention_days: number;
  revoked_token_cleanup_enabled: boolean;
  updated_at: string;
}

export interface DatabaseStats {
  journal_mode: string;
  database_size_bytes: number | null;
  active_indexes: string[];
  table_counts: Record<string, number>;
}

export interface MaintenanceResult {
  archived_incidents: number;
  purged_revoked_tokens: number;
  purged_audit_logs: number;
}

export interface VisionPerformanceMetrics {
  sample_every_n_frames: number;
  max_processing_width: number;
  max_processing_height: number;
  min_inference_interval_ms: number;
  max_inflight_frames: number;
  consecutive_error_recovery_threshold: number;
  inflight_frames: number;
  frames_total: number;
  frames_analyzed: number;
  frames_skipped_sampling: number;
  frames_skipped_backpressure: number;
  inference_errors: number;
  recovery_attempts: number;
  last_inference_ms: number;
  avg_inference_ms: number;
  p95_inference_ms: number;
  cpu_percent: number;
  memory_rss_mb: number;
  per_camera: Record<string, Record<string, number>>;
}
