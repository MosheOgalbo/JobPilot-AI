# LLMOps_docker
slides: 40
extracted_images: 59

## Slide 1 (images=2, layout=TITLE)
### Text
Naya College
Docker for Mlops
### Speaker notes
[none]

## Slide 2 (images=1, layout=TITLE)
### Text
Agenda
Naya College - Data Engineering
What is Docker Container
Creating a docker image
Networking & Volumes
The Docker Registry
Using Docker Containers
### Speaker notes
[none]

## Slide 3 (images=1, layout=TITLE)
### Text
What is Docker
Naya College - Data Engineering
Docker is the popular implementation of a container
A platform for developer and sysadmins
Build, share and run applications in a portable way
An isolation mechanism
Flexible, Lightweight, Secure & Scalable
A fancy process (OS Process + Namespaces)
### Speaker notes
[none]

## Slide 4 (images=3, layout=TITLE)
### Text
Docker vs. Virtual Machine
Naya College - Data Engineering
### Speaker notes
[none]

## Slide 5 (images=1, layout=TITLE)
### Text
Docker Use Cases
Naya College - Data Engineering
Microservices architecture
Multi-tier application (Front End, Mid Tier, Data Tier)
Shared workspace
Build & deployment processes (CI/CD)
Sandbox environment
### Speaker notes
[none]

## Slide 6 (images=1, layout=TITLE)
### Text
Modern Deployment
Naya College - Data Engineering
Containers drives the modern deployment architecture
Deliver a self-contained application
Reduce dependency on the running environment
Reduce operation effort (cost)
Orchestrate multiple containers for a multi-part application (Kubernetes)
### Speaker notes
[none]

## Slide 7 (images=2, layout=TITLE)
### Text
The Docker Engine
Naya College - Data Engineering
### Speaker notes
[none]

## Slide 8 (images=2, layout=TITLE)
### Text
The Docker Architecture
Naya College - Data Engineering
### Speaker notes
[none]

## Slide 9 (images=1, layout=TITLE)
### Text
Underlying Technology
Naya College - Data Engineering
Processes: containers are just regular OS processes
Namespaces: isolated environments (PID, Mount, Network, etc.)
Control Groups (cgrou): Resource limits and control (RAM, CPU, etc.)
Overlay FS: use filesystem layers to construct the container environment
### Speaker notes
[none]

## Slide 10 (images=1, layout=TITLE)
### Text
Docker How-to
Naya College - Data Engineering
Dockerfile: a manifest file describing the container image (recipe)
Build Arguments
Content (filesystem layers)
Mappings (ports, volumes)
Build: build a docker image out of the dockerfile
Tag/Push/Pull: Optionally, tag the image and upload/download it
Run: run the docker image as a container
### Speaker notes
[none]

## Slide 11 (images=1, layout=TITLE)
### Text
Dockerfile: Concept
Naya College - Data Engineering
Create the target filesystem
Copy files from the local directory
Build (prepare) your code
Download utilities
Define mappings
Volumes (filesystems) will the container access
Ports (network “lines”) will the container expose
### Speaker notes
[none]

## Slide 12 (images=1, layout=TITLE)
### Text
Dockerfile Commands
Naya College - Data Engineering
ARG: define a build argument
FROM: import another docker image to be used as a base for your image
RUN: run a shell command (e.g. install utilities, download, create directories/files)
WORKDIR: set the working directory within the image
COPY: copy files into your image from your local directory
ADD: add files into your image (from local/remote source)
CMD / ENTRYPOINT: the default command/script to run when the image starts
EXPOSE: inform that the container listens on a port (just a hint!)
VOLUME: create an anonymous filesystem volume (accessible from outside the container)
### Speaker notes
[none]

## Slide 13 (images=2, layout=TITLE)
### Text
Dockerfile – Examples
Naya College - Data Engineering
Use Ubuntu (Linux distro) as a base image
Specify the tag 22.04 to choose Ubuntu version 22.04
Run a simple “hello world”
### Speaker notes
[none]

## Slide 14 (images=2, layout=TITLE)
### Text
Dockerfile – Examples
Naya College - Data Engineering
Use Ubuntu (Linux distro) as a base image
Specify the tag 22.04 to choose Ubuntu version 22.04
Set the working directory to /app
Copy the script from the local directory
Make the script executable
Set the script as the entry point of the container
### Speaker notes
[none]

## Slide 15 (images=1, layout=TITLE)
### Text
Building Containers
Naya College - Data Engineering
The docker build command builds a container
Use the –f flag to specify the Dockerfile source file (defaults to “Dockerfile”)
Provide the local working directory as the last argument
Use the –t flag to tag the image:
image-name:tag
Image tags default to “latest” if not specified
### Speaker notes
[none]

## Slide 16 (images=2, layout=TITLE)
### Text
Building Containers – Examples
Naya College - Data Engineering
-t hello-world: the image is called hello-world, the “latest” tag is used by default
-f dockerfile_example: use the file dockerfile_example as the Dockerfile
.: Use the current directory as the working directory
### Speaker notes
[none]

## Slide 17 (images=2, layout=TITLE)
### Text
Building Containers – Examples
Naya College - Data Engineering
-t my-app:from-script: the image is called my-app and it has the from-script tag
-f dockerfile_example2: use the file dockerfile_example2 as the Dockerfile
.: Use the current directory as the working directory
Note: the script file (script.sh) is in the same directory as is used inside the dockerfile
### Speaker notes
[none]

## Slide 18 (images=1, layout=TITLE)
### Text
Running Containers
Naya College - Data Engineering
The docker run command runs a container
Use the -t flag to run the container with a TTY terminal
Use the -i flag to run the container with an interactive terminal (e.g. to read input)
Use the --rm flag to make the container temporary (remove when finishes the run)
Use the -d flag to run the container in the background
Use the --name flag to set the name of your containers (not the image!)
Specify the the image to run, e.g. hello-world, hello-world:latest, my-app:from-script
### Speaker notes
[none]

## Slide 19 (images=2, layout=TITLE)
### Text
Running Containers – Examples
Naya College - Data Engineering
### Speaker notes
[none]

## Slide 20 (images=2, layout=TITLE)
### Text
Exercises #1
Naya College - Data Engineering
### Speaker notes
[none]

## Slide 21 (images=1, layout=TITLE)
### Text
Exercise – Dockerfile
Naya College - Data Engineering
Write your name into a file
Create a Dockerfile that:
Uses Ubuntu:latest as its base image
Adds the file with your name into “/name-app/my-name.txt” directory inside the container
Prints the content of the my-name.txt file when the container runs
tip: the cat command prints the content of a file
### Speaker notes
[none]

## Slide 22 (images=1, layout=TITLE)
### Text
Exercise – Docker build
Naya College - Data Engineering
Build the Dockerfile you wrote
Call the image “name-printer”
Use your name as the tag
### Speaker notes
[none]

## Slide 23 (images=1, layout=TITLE)
### Text
Exercise – Docker run
Naya College - Data Engineering
Run the container you built
### Speaker notes
[none]

## Slide 24 (images=2, layout=TITLE)
### Text
Docker Volumes
Naya College - Data Engineering
Volumes are file systems that are shared between the container and the host
Bind mounts are mounts of existing file system directories from the host
tmpfs mounts are filesystem mounts that only live on the host memory
### Speaker notes
[none]

## Slide 25 (images=2, layout=TITLE)
### Text
Using Volumes
Naya College - Data Engineering
Volumes can be bind-mounted when running a docker container
Use the -v flag to mount a volume:
-v host_dir:container_dir
### Speaker notes
[none]

## Slide 26 (images=2, layout=TITLE)
### Text
Using Ports
Naya College - Data Engineering
Ports can be exposed when running a docker container
Use the -p flag to expose a port:
-v host_dir:container_dir
### Speaker notes
[none]

## Slide 27 (images=2, layout=TITLE)
### Text
Docker FS Layers
Naya College - Data Engineering
Docker is built out of multiple filesystem layers
Each layer adds/overwrites the layers below it
Docker uses the overlayfs filesystem to combine the underlying layers
### Speaker notes
[none]

## Slide 28 (images=1, layout=TITLE)
### Text
CMD vs ENTRYPOINT
Naya College - Data Engineering
Both commands support both the shell and exec forms:
Shell: “echo 'hello world’”
Exec: [“echo”, “hello world”]
CMD can be overridden by specifying a command for docker run
ENTRYPOINT cannot be overridden
Use to imply that the container is used for a specific case
### Speaker notes
[none]

## Slide 29 (images=1, layout=TITLE)
### Text
COPY vs ADD
Naya College - Data Engineering
Both commands can be used to copy local files/directories into the container
ADD also supports advanced use cases:
ADD file.tar.gz /app – extract the tar into the directory
ADD https://site.com/file.png – download the file into the docker
### Speaker notes
[none]

## Slide 30 (images=2, layout=TITLE)
### Text
Docker Tag
Naya College - Data Engineering
Use the docker tag command to tag an image
To push an image to a remote registry also include the registry
### Speaker notes
[none]

## Slide 31 (images=1, layout=TITLE)
### Text
Mlops and Docker
Naya College - Data Engineering
Docker's role in MLOps extends beyond containerization; it fosters reproducibility, consistency, and efficiency, making it an indispensable tool in modern machine learning operations.
Consistency Across Environments:
Docker containers ensure that your machine learning application runs the same way on any system, from a developer's laptop to a production server. This consistency eliminates the "it works on my machine" problem, making collaboration smoother among team members.
2. Isolation:
Docker provides an isolated environment for each project or component of a project. This isolation helps in managing dependencies more effectively and avoiding conflicts between different projects or parts of a project.
### Speaker notes
[none]

## Slide 32 (images=1, layout=TITLE)
### Text
Mlops and Docker
Naya College - Data Engineering
3. Scalability:
Docker’s lightweight nature and its ability to be easily integrated into various scaling solutions like Kubernetes make it an excellent choice for scaling machine learning applications. Whether you need to scale up during training or deployment, Docker simplifies the process.
4. Collaboration and CI/CD:
Docker is conducive to Continuous Integration and Continuous Deployment (CI/CD) practices, which are vital for MLOps workflows. It allows teams to automate testing and deployment of machine learning models, thus enabling faster and more reliable deliveries.
### Speaker notes
[none]

## Slide 33 (images=2, layout=TITLE)
### Text
Docker Model\ETL
Naya College - Data Engineering
### Speaker notes
[none]

## Slide 34 (images=1, layout=TITLE)
### Text
Docker Registry
Naya College - Data Engineering
Once you have built your Docker image, you should push it to a Docker registry so that it can be accessed by other systems. Docker Hub is a popular choice, but you can also use private registries or other public registries like Amazon ECR, Google Container Registry, or Azure Container Registry.
### Speaker notes
[none]

## Slide 35 (images=2, layout=TITLE)
### Text
Exercises #1
Naya College - Data Engineering
### Speaker notes
[none]

## Slide 36 (images=1, layout=TITLE)
### Text
Exercise – Mapping Ports
Naya College - Data Engineering
The following image from Docker Hub is an hello world web app: crccheck/hello-world
Run the image:
In the background
Name the container “hello-world-webtest”
Map port 8080 inside the container to port 9999 on your host
Browse to http://localhost:9999 to view the hello world message
### Speaker notes
[none]

## Slide 37 (images=2, layout=TITLE)
### Text
Exercises #2
Naya College - Data Engineering
### Speaker notes
[none]

## Slide 38 (images=1, layout=TITLE)
### Text
Exercise – Mapping Ports
Naya College - Data Engineering
The following image from Docker Hub is an hello world web app: crccheck/hello-world
Run the image:
In the background
Name the container “hello-world-webtest”
Map port 8080 inside the container to port 9999 on your host
Browse to http://localhost:9999 to view the hello world message
### Speaker notes
[none]

## Slide 39 (images=2, layout=TITLE)
### Text
Naya College - Data Engineering
### Speaker notes
[none]

## Slide 40 (images=2, layout=TITLE)
### Text
Naya College - Data Engineering
### Speaker notes
[none]
