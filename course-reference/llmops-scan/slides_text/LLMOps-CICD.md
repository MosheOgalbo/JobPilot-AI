# LLMOps-CICD
slides: 17
extracted_images: 14

## Slide 1 (images=1, layout=Blank)
### Text
MLOps CICD
### Speaker notes
[none]

## Slide 2 (images=1, layout=Blank)
### Text
Software development managed using central version control systems
Every release goes through long cycles (development, test, fix, repeat)
Bundling a release is not a frequent event
Software released in versioned bundles: packages, disks, etc.
Customers actively update their version of the software
Historical SDLC
### Speaker notes
[none]

## Slide 3 (images=1, layout=Blank)
### Text
Bug fixes take long times to arrive (only in following releases)
Improvements occur in non-gradual steps
Bundling a release is triggered manually
The Drawbacks
### Speaker notes
[none]

## Slide 4 (images=0, layout=Blank)
### Text
Significant evolutions in software in recent years and their impact on the SDLC:
Software complexity
Code-base growth
Containers and microservices
The cloud era
Software Evolution
### Speaker notes
[none]

## Slide 5 (images=0, layout=Blank)
### Text
Continuous Integration
Continuously integrate different code pieces and branches
Automatically build and test your code
Continuous Deployment
New versions are automatically bundled and tested
Publish fixes and improvements as soon as they are ready
The Consequences: CI/CD
### Speaker notes
[none]

## Slide 6 (images=4, layout=Blank)
### Text
CI/CD Systems
Common CI/CD systems are:
Jenkins
Travis CI
Circle CI
TeamCity
GoCD
### Speaker notes
[none]

## Slide 7 (images=0, layout=Blank)
### Text
CI/CD Cloud
Aiming to cover the entire pipeline, cloud vendors joined the CI/CD arena
• CI/CD systems backed by cloud vendors do not deploy only to the same cloud, butoften are general purpose
The leading cloud-backed CI/CD systems:
AWS: AWS CodeBuild & AWS CodePipeline
GCP: Google Cloud Build & Google Cloud Run
Azure: Azure Pipelines
### Speaker notes
[none]

## Slide 8 (images=3, layout=Blank)
### Text
VCS-Backed CI/CD
Version Control Systems developed their own CI/CD systems
A natural binding between code management and CI/CD
A single system for the entire SDLC (but the running environment)
The leading VCS-backed CI/CD systems are:
GitHub Actions
GitLab CI/Pipelines
BitBucket Pipelines
### Speaker notes
[none]

## Slide 9 (images=2, layout=Blank)
### Text
Leading IaC Technologies
CD jobs often utilize the following IaC technology:
Terraform: stateful provisioning of (cross-)cloud infrastructure
Helm: manage (define, install, upgrade) K8s applications
AWS CDK / Go CDK / ...: Software Development Kits for the cloud
Use templates for the general deployment skeleton
Use values/variables for the environment-specific details
### Speaker notes
[none]

## Slide 10 (images=1, layout=Blank)
### Text
GitHub Actions – Intro
Configure a workflow to be triggered when an event occurs in your repository
Workflow contains one or more jobs (executed sequentially or simultaneously)
Jobs execute steps sequentially, each step either
### Speaker notes
[none]

## Slide 11 (images=0, layout=Blank)
### Text
GitHub Actions – Events
There is a variety of events that trigger workflows:
Pushing code to a branch
Pushing a new tag
Opening/updating/closing a pull request
Timer (schedule routine workflows)
You can find all events in the documentation
### Speaker notes
[none]

## Slide 12 (images=0, layout=Blank)
### Text
GitHub Actions – Workflows
Each workflow is defined using a yaml file
Place workflow yamls under the .github/workflows directory in your repository
A workflow must define:
What events trigger the workflow
One or more jobs
### Speaker notes
[none]

## Slide 13 (images=0, layout=Blank)
### Text
GitHub Actions – Jobs
Each job runs on a dedicated container inside a virtual machine
A job must define:
The container image to use
One more or steps to execute
### Speaker notes
[none]

## Slide 14 (images=0, layout=Blank)
### Text
GitHub Actions – Steps
Steps that run a script must define the script to run
Steps that use existing actions must define:
The full path and version of the action
All required argument of the action
### Speaker notes
[none]

## Slide 15 (images=1, layout=Blank)
### Text
[NO TEXT — image-only or unreadable shapes]
### Speaker notes
[none]

## Slide 16 (images=0, layout=Blank)
### Text
GitHub Actions – References
GitHub Actions full documentation
Walkthrough: Learn GitHub Actions
Quickstart for GitHub Actions
GitHub Actions Marketplace (free)
### Speaker notes
[none]

## Slide 17 (images=0, layout=Blank)
### Text
THANK YOU
### Speaker notes
[none]
