"""Setup script for Lumina."""

from setuptools import find_packages, setup

with open("README.md", encoding="utf-8") as f:
    long_description = f.read()

setup(
    name="lumina",
    version="0.2.0",
    description="A small graphics scripting language that compiles to C + raylib",
    long_description=long_description,
    long_description_content_type="text/markdown",
    url="https://github.com/Breddy67/Lumina",
    packages=find_packages(exclude=["tests"]),
    package_data={"lumina": ["runtime.c"]},
    classifiers=[
        "Programming Language :: Python :: 3",
        "License :: OSI Approved :: MIT License",
        "Operating System :: OS Independent",
    ],
    python_requires=">=3.9",
    entry_points={"console_scripts": ["lumina=lumina.main:main"]},
)
