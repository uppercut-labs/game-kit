export {
  CappyAdapter,
  type AdapterHandler,
  type CappyAdapterOptions,
  type DisposeReason,
  type ExtensionFields,
  type Operation,
  type OperationContext,
  type OperationResult,
  type ReplayRequest,
  type ScenarioRequest,
  type WebSocketConstructor,
  type WebSocketLike,
} from './client.js';
export { type LaunchEnvironment, optionValue, readLaunchEnvironment } from './env.js';
export { CappyAdapterError, CappyRejectedError, failureCode, failureMessage } from './errors.js';
export { fileSha256, followLines, type FollowLinesOptions, type LineFollower } from './files.js';
export {
  followOperationLog,
  type FollowOperationLogOptions,
  type LogCompletedMarker,
  type LogEvent,
  type LogEventMarker,
  type LogFailedMarker,
  type LogMarker,
  type LogMatch,
  type LogStartedMarker,
} from './log-operation.js';
export {
  countMovieFrames,
  FRAME_RATE_ENV,
  frameTimeMs,
  MOVIE_AUDIO_NAME,
  type MovieLaunch,
  movieFrameName,
  movieFramePath,
  readMovieLaunch,
} from './movie.js';
export {
  createOfflineRenderer,
  type OfflineRenderEvent,
  type OfflineRenderOutput,
  type OfflineRenderRequest,
  type OfflineRenderer,
  type OfflineRendererOptions,
} from './offline-renderer.js';
export { type ExitInfo, type ManagedProcess, ProcessExitError, type ProcessOptions, ProcessSupervisor } from './process.js';
export {
  type AdapterMessage,
  assertValidRegistry,
  type ControllerMessage,
  ENDPOINT_ENV,
  ERROR_CODES,
  type ErrorCode,
  EVENT_NAME_PATTERN,
  type FileReplay,
  type HelloMessage,
  type Identity,
  type InlineReplay,
  MAX_FAILURE_CODE_LENGTH,
  MAX_FAILURE_MESSAGE_LENGTH,
  MAX_INLINE_REPLAY_BYTES,
  MAX_MESSAGE_BYTES,
  OPERATION_ID_PATTERN,
  type ParameterType,
  type ParameterValue,
  type Presentation,
  PROTOCOL_VERSION,
  type ReplayHandoff,
  type ScenarioDefinition,
  type ScenarioParameterSpec,
  TOKEN_ENV,
  type Welcome,
} from './protocol.js';
export { fileReplay, inlineReplay, readReplayHandoff } from './replay.js';
export { OutputRing } from './ring.js';
export { runAdapter, type RunAdapterOptions } from './run.js';
