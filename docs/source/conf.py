# Sphinx configuration for ASTRA documentation

project = 'ASTRA'
copyright = '2024 Texas Instruments Incorporated - https://www.ti.com'
author = 'Texas Instruments'
release = '3.0.0'

extensions = [
    'sphinx.ext.autodoc',
    'sphinx.ext.napoleon',
    'sphinx.ext.intersphinx',
    'sphinx_rtd_theme',
]

templates_path = ['_templates']
exclude_patterns = ['_build', 'Thumbs.db', '.DS_Store']

html_theme = 'sphinx_rtd_theme'
html_static_path = ['_static']
html_logo = None
html_title = 'ASTRA - Automated System Test Robot Application'

html_theme_options = {
    'logo_only': False,
    'display_version': True,
    'prev_next_buttons_location': 'bottom',
    'style_external_links': False,
    'collapse_navigation': True,
    'sticky_navigation': True,
    'navigation_depth': 4,
    'includehidden': True,
}

autodoc_typehints = 'description'
autodoc_member_order = 'bysource'

intersphinx_mapping = {
    'python': ('https://docs.python.org/3', None),
    'robotframework': ('https://docs.robotframework.org/', None),
}
