"""Lakeflow Declarative Pipelines（Bronze / Silver）の定義パッケージ。

パイプライン実行時はこのフォルダがルートとして `sys.path` に入り、各モジュールは
`bronze_specs` のように直接 import される。そのため、ここでは何も re-export しない。
"""
