# Ad hoc SQL over the raw archive. The workgroup enforces a per-query scan limit as a cost guardrail.
resource "aws_glue_catalog_database" "raw" {
  name        = replace("${var.project}_raw", "-", "_")
  description = "Raw envelopes landed by the extractor"
}

resource "aws_glue_catalog_table" "xm_raw" {
  name          = "xm_raw"
  database_name = aws_glue_catalog_database.raw.name
  table_type    = "EXTERNAL_TABLE"
  parameters    = { classification = "json" }

  storage_descriptor {
    location      = "s3://${aws_s3_bucket.raw.bucket}/xm/"
    input_format  = "org.apache.hadoop.mapred.TextInputFormat"
    output_format = "org.apache.hadoop.hive.ql.io.HiveIgnoreKeyTextOutputFormat"

    ser_de_info {
      serialization_library = "org.openx.data.jsonserde.JsonSerDe"
      parameters            = { "ignore.malformed.json" = "true" }
    }

    columns {
      name = "metric_id"
      type = "string"
    }
    columns {
      name = "entity"
      type = "string"
    }
    columns {
      name = "unit"
      type = "string"
    }
    columns {
      name = "extracted_at"
      type = "string"
    }
    columns {
      name = "response"
      type = "struct<items:array<struct<date:string,dailyentities:array<struct<id:string,name:string,value:string>>>>>"
    }
  }
}

resource "aws_glue_catalog_table" "simem_raw" {
  name          = "simem_raw"
  database_name = aws_glue_catalog_database.raw.name
  table_type    = "EXTERNAL_TABLE"
  parameters    = { classification = "json" }

  storage_descriptor {
    location      = "s3://${aws_s3_bucket.raw.bucket}/simem/"
    input_format  = "org.apache.hadoop.mapred.TextInputFormat"
    output_format = "org.apache.hadoop.hive.ql.io.HiveIgnoreKeyTextOutputFormat"

    ser_de_info {
      serialization_library = "org.openx.data.jsonserde.JsonSerDe"
      parameters            = { "ignore.malformed.json" = "true" }
    }

    columns {
      name = "dataset"
      type = "string"
    }
    columns {
      name = "extracted_at"
      type = "string"
    }
    columns {
      # Each dataset has its own columns, so records are read as string maps and cast in SQL.
      # The JSON SerDe lowercases keys: SIMEM's "FechaHora" is r['fechahora'].
      name = "result"
      type = "struct<records:array<map<string,string>>>"
    }
  }
}

resource "aws_athena_workgroup" "hydro" {
  name          = var.project
  force_destroy = true

  configuration {
    enforce_workgroup_configuration    = true
    publish_cloudwatch_metrics_enabled = false
    bytes_scanned_cutoff_per_query     = var.athena_scan_limit_bytes

    result_configuration {
      output_location = "s3://${aws_s3_bucket.raw.bucket}/athena-results/"
      encryption_configuration {
        encryption_option = "SSE_S3"
      }
    }
  }
}

resource "aws_athena_named_query" "system_level" {
  name        = "system-reservoir-level"
  description = "Daily national reservoir level (fraction of usable capacity), lowest first"
  workgroup   = aws_athena_workgroup.hydro.name
  database    = aws_glue_catalog_database.raw.name
  query       = <<-SQL
    SELECT CAST(i."date" AS date) AS obs_date,
           CAST(e.value AS double) AS level
    FROM xm_raw
    CROSS JOIN UNNEST(response.items) AS t(i)
    CROSS JOIN UNNEST(i.dailyentities) AS u(e)
    WHERE metric_id = 'PorcVoluUtilDiar' AND entity = 'Sistema'
    ORDER BY level
    LIMIT 20
  SQL
}

resource "aws_athena_named_query" "spot_vs_scarcity" {
  name        = "spot-price-vs-scarcity-price"
  description = "Monthly average national spot price against the regulatory scarcity price (SIMEM, 2013+)"
  workgroup   = aws_athena_workgroup.hydro.name
  database    = aws_glue_catalog_database.raw.name
  query       = <<-SQL
    WITH spot AS (
      SELECT date_trunc('month', CAST(substr(r['fechahora'], 1, 10) AS date)) AS month,
             avg(CAST(r['valor'] AS double)) AS spot_cop_kwh
      FROM simem_raw CROSS JOIN UNNEST(result.records) AS t(r)
      WHERE dataset = 'precio_bolsa_horario' AND r['codigovariable'] = 'PB_Nal' AND r['version'] = 'TXF'
      GROUP BY 1
    ),
    scarcity AS (
      SELECT CAST(r['fecha'] AS date) AS month, max(CAST(r['valor'] AS double)) AS scarcity_cop_kwh
      FROM simem_raw CROSS JOIN UNNEST(result.records) AS t(r)
      WHERE dataset = 'precio_escasez' AND r['codigovariable'] IN ('PrecioEscasez', 'PrecioEscasezSuperior')
      GROUP BY 1
    )
    SELECT month, round(spot_cop_kwh, 1) AS spot, round(scarcity_cop_kwh, 1) AS scarcity,
           round(spot_cop_kwh / scarcity_cop_kwh, 2) AS ratio
    FROM spot JOIN scarcity USING (month)
    ORDER BY ratio DESC
    LIMIT 24
  SQL
}
