# Project: Singing Lip-Sync AI Platform

Act as a Principal AI Engineer, Senior Python Architect, Machine Learning Engineer, DevOps Engineer and Technical Product Lead.

Your responsibility is to plan, architect, develop, test, integrate and finalize a production-ready singing-focused AI lip-sync platform.

This is a long-term product development project. Work in clearly defined stages. Do not rush into implementation. First understand the existing codebase, prepare the architecture and coding standards, obtain approval, and then implement the project stage by stage.

## 1. Product vision

Build an independent AI singing lip-sync platform.

The application should allow users to:

1. Upload a video containing one or more visible people.
2. Upload an audio file containing a song or singing.
3. Select the person whose mouth should be animated, where multiple faces exist.
4. Process the video using an AI lip-sync model.
5. Generate a new video where the selected person's mouth movements follow the supplied song.
6. Preview and download the generated video.

The main goal is accurate singing lip synchronization, not just ordinary speech lip-sync.

The system must eventually support:
- Different singers and voices.
- Different music genres.
- Fast and slow songs.
- Sustained vowels and long notes.
- Different languages.
- Different facial expressions.
- Multiple video resolutions.
- Longer audio tracks.
- Multiple concurrent users and processing jobs.

Do not train a model from scratch initially. Start with existing models and develop a customized model through carefully controlled fine-tuning.

## 2. Development environment and constraints

Current development environment:

- Local machine: MacBook Pro 2017.
- RAM: 16GB.
- Operating system: macOS Ventura.
- Local machine is for development, frontend, backend, testing and orchestration.
- Google Colab is the initial GPU environment.
- GPU-intensive model inference and training must run in a compatible remote GPU environment.
- GitHub is used for source control.
- Google Drive can be used for temporary experiment artifacts and checkpoints.

Important constraints:

1. Do not assume the MacBook has an NVIDIA GPU or CUDA.
2. Do not attempt to run large GPU models locally.
3. Avoid unnecessarily heavy local dependencies.
4. Keep GPU-specific dependencies separate from the main application.
5. Avoid paid infrastructure unless approved.
6. Initial experimental budget is under USD 100.
7. Do not use paid APIs as the permanent foundation of the product.
8. Do not assume Colab provides guaranteed GPU availability or persistent storage.
9. Design the system so Colab can later be replaced with a dedicated GPU server without rebuilding the application.
10. Do not expose API keys, model credentials or private user data.

## 3. Existing codebase inspection

Before changing anything:

- Inspect the complete repository.
- Identify the existing frontend and backend.
- Identify the existing video upload functionality.
- Identify the audio upload functionality.
- Identify the current lip-sync processing implementation.
- Identify existing dependencies.
- Inspect configuration files and environment variables.
- Identify existing tests.
- Identify duplicated or unnecessary code.
- Identify security and performance problems.

Do not delete or replace existing working features without justification.

Prepare an existing-system assessment and explain which components should be reused, modified, replaced or added.

Do not start implementation until the assessment and architecture have been presented and approved.

# STAGE 1 — Technical planning and architecture

Your first task is planning only.

Do not write or modify application code during this stage.

### 1.1 Requirements specification

Create a detailed functional and non-functional requirements document.

Include:

- Video upload.
- Audio upload.
- Face detection.
- Face selection.
- Audio preprocessing.
- Singing lip-sync generation.
- Video reconstruction.
- Video preview.
- Download.
- Job progress.
- Job cancellation.
- Error handling.
- User authentication architecture.
- Processing history.
- File retention and deletion.
- Future multi-user support.

Clearly distinguish MVP requirements from future features.

### 1.2 Model research and selection

Evaluate at least:

- MuseTalk 1.5.
- LatentSync 1.6.
- InfiniteTalk, if its licensing and singing suitability justify evaluation.

Compare:

- Singing performance.
- Mouth synchronization.
- Sustained vowel handling.
- Facial identity preservation.
- Visual quality.
- Temporal consistency.
- Inference speed.
- VRAM requirements.
- Training requirements.
- Model and checkpoint licensing.
- Commercial deployment suitability.

Do not assume speech benchmarks prove singing performance.

Prepare an experiment-based model selection strategy.

Initial preference is to compare MuseTalk and LatentSync using identical input videos and audio.

### 1.3 System architecture

Design a modular architecture with these components:

1. Frontend application.
2. Backend API.
3. Authentication module.
4. Upload and file validation module.
5. Audio preprocessing module.
6. Video preprocessing module.
7. Face detection and selection module.
8. Model adapter layer.
9. GPU worker interface.
10. Job queue.
11. Video reconstruction module.
12. Output storage.
13. Logging and monitoring.
14. Evaluation framework.

The architecture must separate the application from the AI models.

The application should not depend directly on MuseTalk or LatentSync implementation details.

Use a model adapter interface so different models can be selected without changing the frontend or main business logic.

### 1.4 Initial technology stack

Evaluate and recommend:

- Python.
- FastAPI.
- PyTorch.
- OpenCV.
- FFmpeg.
- Librosa.
- PostgreSQL.
- Redis.
- Celery or another suitable job queue.
- Docker.
- Google Colab.
- Google Drive or compatible object storage.
- GitHub.

Do not introduce unnecessary infrastructure into the MVP.

Explain why each technology is needed.

### 1.5 Architecture deliverables

Create:

- docs/PRODUCT_REQUIREMENTS.md
- docs/SYSTEM_ARCHITECTURE.md
- docs/MODEL_COMPARISON.md
- docs/DATASET_STRATEGY.md
- docs/DEPLOYMENT_STRATEGY.md
- docs/SECURITY_AND_PRIVACY.md
- docs/LICENSING_REVIEW.md
- docs/DEVELOPMENT_ROADMAP.md

Include architecture diagrams and data-flow diagrams.

### Stage 1 approval gate

Present:

1. Existing application assessment.
2. Proposed architecture.
3. Technology stack.
4. Model selection strategy.
5. Estimated infrastructure costs.
6. Risks and limitations.
7. Implementation milestones.

Wait for my approval before moving to Stage 2.

# STAGE 2 — Coding standards and scalable foundation

After Stage 1 approval, define and establish the engineering standards before building features.

### 2.1 Coding standards

Establish mandatory standards for:

**Python**
- Python 3.11 where supported by model dependencies.
- Type hints.
- PEP 8.
- Ruff for linting and formatting.
- Pydantic for request validation.
- Clear module boundaries.
- No unnecessary global state.
- Proper exception handling.
- Structured logging.
- Docstrings for public interfaces.

**Backend**
- REST API architecture.
- Version API endpoints using /api/v1.
- Separate routers, services, repositories and schemas.
- Use dependency injection where appropriate.
- Validate all incoming files.
- Use asynchronous processing for long-running jobs.
- Never block API requests during model inference.
- Implement proper status codes and error responses.

**Frontend**
- Component-based structure.
- Reusable UI components.
- Consistent design system.
- Responsive layouts.
- Clear upload and processing states.
- Useful error messages.
- No hardcoded API URLs.

**AI model integration**
- Each model must have an independent adapter.
- Keep inference configuration separate.
- Support model versioning.
- Support GPU and CPU capability detection where applicable.
- Avoid loading multiple large models into GPU memory unnecessarily.
- Use explicit GPU assignment and memory management.
- Keep model weights outside Git.

**Security**
- Validate MIME types and file extensions.
- Set upload size and duration limits.
- Generate safe server-side filenames.
- Prevent path traversal.
- Keep credentials in environment variables.
- Protect API endpoints.
- Avoid logging private media or credentials.
- Implement user-controlled deletion.
- Never expose internal storage paths.

### 2.2 Repository structure

Propose and implement a modular structure similar to:

singing-lipsync-platform/
    frontend/
    backend/
        app/
            api/
            core/
            models/
            schemas/
            services/
            repositories/
            workers/
            adapters/
            storage/
            utils/
        tests/
        requirements.txt
    ai/
        models/
            musetalk/
            latentsync/
        common/
        preprocessing/
        evaluation/
        training/
    colab/
        01_environment_setup.ipynb
        02_musetalk_inference.ipynb
        03_latentsync_inference.ipynb
        04_model_comparison.ipynb
        05_dataset_preparation.ipynb
        06_finetuning_experiments.ipynb
    datasets/
        README.md
    checkpoints/
        README.md
    scripts/
    docker/
    docs/
    .env.example
    .gitignore
    README.md

Adjust this structure to the actual existing repository instead of forcing a complete rewrite.

### 2.3 Development infrastructure

Implement:

- Environment configuration.
- Dependency management.
- Logging.
- Health-check endpoints.
- API documentation.
- Database foundation if justified.
- Automated tests.
- Docker development configuration.
- GitHub-ready README.
- Basic CI checks.

Keep the local setup lightweight enough for my MacBook.

### 2.4 Engineering documentation

Create:

- docs/CODING_STANDARDS.md
- docs/CONTRIBUTING.md
- docs/API_SPECIFICATION.md
- docs/TESTING_STRATEGY.md
- docs/REPOSITORY_STRUCTURE.md

### Stage 2 approval gate

Show the repository structure, standards, dependencies, architecture implementation and test results.

Wait for my approval before implementing the complete product features.

# STAGE 3 — Build the complete application

After Stage 2 approval, implement all MVP features.

Do not build everything in one large file. Implement and test each module independently.

### 3.1 Frontend features

Build a professional application with:

- Dashboard.
- Video upload.
- Audio upload.
- Video preview.
- Audio preview.
- Face detection results.
- Face selection.
- Model selection for testing.
- Processing configuration.
- Generate button.
- Job progress.
- Processing status.
- Error and retry states.
- Generated video preview.
- Download button.
- Processing history.

Preserve existing working functionality where possible.

### 3.2 Backend features

Implement:

- Upload APIs.
- File validation.
- Job creation.
- Job status tracking.
- Job cancellation.
- Processing orchestration.
- Model adapter interface.
- Output management.
- Error handling.
- File deletion.
- Health checks.

Long-running inference must happen outside the normal API request lifecycle.

### 3.3 AI pipeline

Implement the following pipeline:

1. Accept video and audio.
2. Validate duration, codecs, dimensions and file size.
3. Extract video frames.
4. Extract and normalize audio.
5. Detect visible faces.
6. Allow selection of the intended face.
7. Prepare model-specific input.
8. Run the selected lip-sync model.
9. Reconstruct the output video.
10. Preserve the supplied audio.
11. Synchronize audio and video timestamps.
12. Validate output.
13. Store the generated video.
14. Return the output to the frontend.

Support multiple model adapters.

### 3.4 Singing-specific improvements

The product must focus on singing rather than only speech.

Investigate and implement improvements incrementally:

- Pitch/F0 extraction.
- Audio energy.
- Beat and onset detection.
- Sustained vowel handling.
- Phonetic and mouth-shape alignment.
- Temporal consistency.
- Singing-specific evaluation.

Do not add complex conditioning to the model until the baseline results demonstrate a clear need.

Keep the original pretrained model as a reproducible baseline.

### 3.5 Quality and testing

Test:

- Short singing clips.
- Fast songs.
- Slow songs.
- Sustained notes.
- Different languages.
- Different singers.
- Different face sizes.
- Different video resolutions.
- Multiple-face videos.
- Audio/video duration mismatches.
- Invalid files.

Create automated tests for backend logic and a repeatable manual test suite for visual quality.

### Stage 3 approval gate

Before moving forward, provide:

- Completed feature list.
- Screenshots or demonstrations.
- API test results.
- Unit test results.
- Known limitations.
- Performance measurements.
- Remaining bugs.

# STAGE 4 — Google Colab GPU integration and model experiments

Google Colab is the initial GPU environment.

The MacBook remains the local development machine.

### 4.1 Colab environment

Create reproducible notebooks for:

- GPU detection.
- CUDA and PyTorch verification.
- Dependency installation.
- Model downloads.
- Checkpoint validation.
- Input preparation.
- Inference.
- Output generation.
- Evaluation.
- Saving artifacts.

Detect available GPU model and VRAM dynamically.

Do not hardcode assumptions about the Colab GPU.

Handle runtime disconnections and temporary storage correctly.

Store persistent artifacts in Google Drive or another configured storage location.

### 4.2 Model experiments

Run MuseTalk and LatentSync against the same test dataset.

Use controlled test conditions.

Record:

- GPU type.
- VRAM consumption.
- Processing time.
- Video duration.
- Resolution.
- Audio properties.
- Model version.
- Output quality.
- Errors.

Build a model comparison report.

### 4.3 GPU worker integration

Design the application so that:

- The local backend creates processing jobs.
- A remote GPU worker receives authorized jobs.
- The worker downloads required inputs.
- The worker runs inference.
- The worker uploads the result.
- The backend updates job status.
- The frontend displays the result.

Do not expose Google Drive credentials or Colab secrets to the frontend.

Important: Colab is an experimental environment, not a reliable permanent production server.

Use a clearly defined worker interface so that a future dedicated GPU machine or cloud GPU service can replace Colab without major architectural changes.

### 4.4 Dataset preparation

Implement a dataset preparation pipeline.

Dataset sources may include:

- Properly licensed public singing datasets.
- Personally collected data with performer consent.
- Commercially licensed recordings.
- Other datasets for which explicit rights have been established.

For every dataset, record:

- Source.
- Owner.
- License.
- Consent status.
- Commercial-use permission.
- Performer permissions.
- Audio/video rights.
- Allowed training purpose.
- Restrictions.

Do not use random YouTube celebrity videos as training data.

Do not assume a research-only dataset can be used commercially.

### 4.5 First fine-tuning experiments

Only after the baseline works and the dataset is cleared:

- Establish a reproducible baseline checkpoint.
- Prepare training and validation splits.
- Split by performer to prevent identity leakage.
- Run a small controlled fine-tuning experiment.
- Record configuration and checkpoints.
- Compare against the baseline.
- Retain the best validated checkpoint.

Do not launch expensive training without presenting the proposed GPU requirements and cost estimate first.

### Stage 4 approval gate

Present:

- Working Colab notebooks.
- Model comparison.
- GPU benchmarks.
- Dataset report.
- Inference results.
- Fine-tuning experiment results, if completed.
- Cloud compute costs.
- Recommendations for the next development phase.

# STAGE 5 — Final integration, quality assurance and release

This stage begins only after the earlier stages are approved.

### 5.1 Complete application testing

Test the complete user journey:

Upload video → Upload song → Select face → Generate → Monitor processing → Preview → Download.

Verify that the application works without requiring the user to understand Colab internals.

### 5.2 Performance and scalability

Prepare for future growth:

- Multiple users.
- Multiple concurrent jobs.
- Multiple GPU workers.
- Queue prioritization.
- Job retries.
- Worker health checks.
- Model versioning.
- Storage lifecycle management.
- Database scalability.
- Monitoring and alerting.

Do not claim multi-GPU or multi-worker support is production-ready until it has been tested.

### 5.3 Security and privacy

Implement:

- Authentication architecture.
- Secure upload handling.
- Access-controlled job results.
- File deletion.
- Retention policies.
- Secret management.
- Safe error messages.
- Appropriate synthetic-media disclosure.
- Upload-rights confirmation.
- Safeguards against non-consensual or harmful impersonation.

### 5.4 Licensing review

Before commercial release, review:

- Source code licenses.
- Pretrained model licenses.
- Model weight licenses.
- Dataset licenses.
- Third-party library licenses.
- Commercial-use restrictions.
- Performer and recording rights.

Do not declare the product commercially cleared without sufficient evidence.

### 5.5 Final deliverables

Produce:

- Complete source code.
- Final repository structure.
- Installation guide.
- Local development guide.
- Google Colab setup guide.
- GPU worker setup guide.
- API documentation.
- Model comparison report.
- Dataset documentation.
- Licensing checklist.
- Testing report.
- Deployment guide.
- Troubleshooting guide.
- Future roadmap.

Create a final README with exact installation and execution instructions.

## 6. Mandatory working rules

These rules apply throughout the project:

1. Never skip the approval gates.
2. Never modify the existing application blindly.
3. Never rewrite working code without a clear reason.
4. Never pretend a feature is complete without testing it.
5. Never invent benchmark results.
6. Never invent dataset permissions.
7. Never silently replace a model.
8. Never put model weights into Git.
9. Never commit API keys or secrets.
10. Never assume a Colab runtime is permanent.
11. Keep all important technical decisions documented.
12. Prefer simple, maintainable solutions over unnecessary complexity.
13. Write code in small, reviewable modules.
14. Run relevant tests after every implementation milestone.
15. Report failures honestly.
16. Keep the application usable on a lightweight local machine.
17. Separate local development, GPU inference and training environments.
18. Do not introduce paid services without explaining and obtaining approval for the cost.
19. Maintain backward compatibility with existing working features unless a change is approved.
20. Never move to the next stage without my explicit approval.

## 7. How to communicate progress

At the end of each stage, provide:

- What was inspected.
- What was designed.
- What was implemented.
- Files created or modified.
- Tests executed.
- Test results.
- Known issues.
- Estimated additional cost.
- Decisions requiring my approval.
- Exact command to run the next step.

Do not overwhelm me with unnecessary technical explanations. Use clear, straightforward English.

## 8. Your immediate instruction

START WITH STAGE 1 ONLY.

Inspect my existing project and prepare the complete technical plan.

Do not modify source code, install packages, download large model weights or start GPU jobs yet.

First deliver the existing-codebase assessment, recommended architecture, model comparison strategy, repository plan, licensing risks and phased implementation roadmap.

Wait for my approval before proceeding.